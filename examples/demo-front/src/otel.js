// 시연 브라우저의 OpenTelemetry 설정. `npm run build` 로 otel.bundle.js 를 만든다.
// 페이지 로드와 fetch 를 계측하고, Spring(8102)으로 가는 요청에 traceparent 를 붙여
// demo-front → demo-spring → AI 서버가 한 trace 로 이어지게 한다.
import { context, diag, DiagConsoleLogger, DiagLogLevel, propagation, trace, SpanStatusCode } from '@opentelemetry/api';
import { W3CTraceContextPropagator } from '@opentelemetry/core';
import { OTLPTraceExporter } from '@opentelemetry/exporter-trace-otlp-http';
import { registerInstrumentations } from '@opentelemetry/instrumentation';
import { DocumentLoadInstrumentation } from '@opentelemetry/instrumentation-document-load';
import { FetchInstrumentation } from '@opentelemetry/instrumentation-fetch';
import { defaultResource, resourceFromAttributes } from '@opentelemetry/resources';
import { BatchSpanProcessor, StackContextManager, TracerProvider } from '@opentelemetry/sdk-trace';

// 주소에 ?otel_debug=1 을 붙이면 SDK 내부 로그를 콘솔에 남긴다.
if (new URLSearchParams(window.location.search).has('otel_debug')) {
  diag.setLogger(new DiagConsoleLogger(), DiagLogLevel.DEBUG);
}

const host = window.location.hostname;
const collectorUrl = `http://${host}:4318/v1/traces`;

const provider = new TracerProvider({
  // 기본 자원(telemetry.sdk.language=webjs 등)을 유지한다. 분석기는 이 값으로 브라우저 구간을 가려 PC 시계 차이를 맞춘다.
  resource: defaultResource().merge(resourceFromAttributes({ 'service.name': 'demo-front' })),
  spanProcessors: [new BatchSpanProcessor({ exporter: new OTLPTraceExporter({ url: collectorUrl }), scheduledDelayMillis: 1000 })],
});
trace.setGlobalTracerProvider(provider);
context.setGlobalContextManager(new StackContextManager().enable());
propagation.setGlobalPropagator(new W3CTraceContextPropagator());

registerInstrumentations({
  instrumentations: [
    new DocumentLoadInstrumentation(),
    new FetchInstrumentation({
      propagateTraceHeaderCorsUrls: [/:8102\//],
      ignoreUrls: [/:4318\//],
    }),
  ],
});

// app.js 가 쓰는 작은 도우미. 질문 한 건을 span 하나로 감싸 fetch span 의 부모로 둔다.
window.demoTracing = {
  tracer: trace.getTracer('demo-front'),
  startChat(attrs) {
    const span = this.tracer.startSpan('chat.submit', { attributes: attrs });
    return {
      span,
      traceId: span.spanContext().traceId,
      // fn 안에서 동기로 시작한 fetch 가 이 span 을 부모로 갖는다.
      run(fn) {
        return context.with(trace.setSpan(context.active(), span), fn);
      },
      firstChunk() {
        span.addEvent('stream.first_chunk_to_user');
      },
      end(error) {
        if (error) {
          span.recordException(error);
          span.setStatus({ code: SpanStatusCode.ERROR, message: String(error.message || error).slice(0, 500) });
        }
        span.end();
      },
    };
  },
};
