package dev.reqtrace.demo;

import co.elastic.clients.transport.rest5_client.low_level.Rest5ClientBuilder;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.Base64;
import java.util.List;
import org.apache.hc.client5.http.impl.nio.PoolingAsyncClientConnectionManagerBuilder;
import org.apache.hc.client5.http.ssl.ClientTlsStrategyBuilder;
import org.apache.hc.client5.http.ssl.NoopHostnameVerifier;
import org.apache.hc.client5.http.ssl.TrustAllStrategy;
import org.apache.hc.core5.http.Header;
import org.apache.hc.core5.http.HttpHeaders;
import org.apache.hc.core5.http.message.BasicHeader;
import org.apache.hc.core5.ssl.SSLContextBuilder;
import org.springframework.boot.elasticsearch.autoconfigure.ElasticsearchConnectionDetails;
import org.springframework.boot.elasticsearch.autoconfigure.ElasticsearchConnectionDetails.Node;
import org.springframework.boot.elasticsearch.autoconfigure.Rest5ClientBuilderCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * 시연 기록용 ES 연결. DEMO_ES_URL·DEMO_ES_USER·DEMO_ES_PASSWORD 로만 붙고, 주소가 없으면 기동하지 않는다.
 * AI 서버로 넘기는 ES_SERVER_URL 과 같은 주소면 공용 ES 에 쓰게 되므로 기동하지 않는다.
 * 인증은 Basic 헤더를 처음부터 붙인다. Boot 기본값은 401 을 받은 뒤 다시 보내 ES 호출마다 왕복이 두 번이 된다.
 */
@Configuration
public class DemoEsConfig {

    @Bean
    ElasticsearchConnectionDetails demoEsConnection(DemoSettings s) {
        String url = s.demoEsUrl();
        if (url == null) {
            throw new IllegalStateException("DEMO_ES_URL(시연 기록용 ES 주소)이 없습니다. deploy/start_spring_with_auth.sh 로 띄우거나 "
                    + "DEMO_ES_URL·DEMO_ES_USER·DEMO_ES_PASSWORD 를 주세요");
        }
        if (url.equals(s.esServerUrl())) {
            throw new IllegalStateException("DEMO_ES_URL 이 AI 서버용 ES_SERVER_URL 과 같습니다. 시연 기록은 따로 둔 ES 에만 씁니다");
        }
        URI uri = URI.create(url);
        Node node = new Node(uri.getHost(), uri.getPort() == -1 ? 9200 : uri.getPort(),
                "https".equals(uri.getScheme()) ? Node.Protocol.HTTPS : Node.Protocol.HTTP);
        return () -> List.of(node);
    }

    /** Basic 인증 헤더 값. 아이디가 없으면 null(인증 없이 붙는다). */
    static String basicAuth(String user, String password) {
        if (user == null) {
            return null;
        }
        String pair = user + ":" + (password == null ? "" : password);
        return "Basic " + Base64.getEncoder().encodeToString(pair.getBytes(StandardCharsets.UTF_8));
    }

    /** 인증 헤더를 붙이고, DEMO_ES_INSECURE=true 일 때만 인증서·호스트 이름 검증을 끈다(시연 ES 가 자체 서명 인증서일 때). */
    @Bean
    Rest5ClientBuilderCustomizer demoEsClient(DemoSettings s) {
        return new Rest5ClientBuilderCustomizer() {
            @Override
            public void customize(Rest5ClientBuilder builder) {
                String auth = basicAuth(s.demoEsUser(), s.demoEsPassword());
                if (auth != null) {
                    builder.setDefaultHeaders(new Header[] {new BasicHeader(HttpHeaders.AUTHORIZATION, auth)});
                }
            }

            @Override
            public void customize(PoolingAsyncClientConnectionManagerBuilder connections) {
                if (!s.demoEsInsecure()) {
                    return;
                }
                try {
                    connections.setTlsStrategy(ClientTlsStrategyBuilder.create()
                            .setSslContext(SSLContextBuilder.create().loadTrustMaterial(TrustAllStrategy.INSTANCE).build())
                            .setHostnameVerifier(NoopHostnameVerifier.INSTANCE)
                            .buildAsync());
                } catch (GeneralSecurityException e) {
                    throw new IllegalStateException("시연 ES TLS 설정 실패", e);
                }
            }
        };
    }
}
