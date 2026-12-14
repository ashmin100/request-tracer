package dev.reqtrace.demo;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

import org.junit.jupiter.api.Test;
import org.springframework.boot.elasticsearch.autoconfigure.ElasticsearchConnectionDetails;
import org.springframework.boot.elasticsearch.autoconfigure.ElasticsearchConnectionDetails.Node;

class DemoEsConfigTest {

    private final DemoSettings settings = mock(DemoSettings.class);

    @Test
    void 시연_ES_주소가_없으면_기동하지_않는다() {
        assertThatThrownBy(() -> new DemoEsConfig().demoEsConnection(settings))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("DEMO_ES_URL");
    }

    @Test
    void AI_서버용_ES_와_같은_주소면_기동하지_않는다() {
        when(settings.demoEsUrl()).thenReturn("https://es:9200");
        when(settings.esServerUrl()).thenReturn("https://es:9200");
        assertThatThrownBy(() -> new DemoEsConfig().demoEsConnection(settings))
                .isInstanceOf(IllegalStateException.class).hasMessageContaining("ES_SERVER_URL");
    }

    @Test
    void 주소를_시연_변수에서만_읽는다() {
        when(settings.demoEsUrl()).thenReturn("https://demo-es.example:9200");
        when(settings.esServerUrl()).thenReturn("https://other:9200");

        ElasticsearchConnectionDetails details = new DemoEsConfig().demoEsConnection(settings);

        assertThat(details.getNodes()).containsExactly(new Node("demo-es.example", 9200, Node.Protocol.HTTPS));
    }

    @Test
    void 아이디가_있을_때만_Basic_인증_헤더를_만든다() {
        assertThat(DemoEsConfig.basicAuth("u", "p")).isEqualTo("Basic dTpw");
        assertThat(DemoEsConfig.basicAuth(null, "p")).isNull();
    }
}
