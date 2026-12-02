package dev.reqtrace.demo.data;

import co.elastic.clients.elasticsearch.ElasticsearchClient;
import co.elastic.clients.elasticsearch._types.query_dsl.Query;
import co.elastic.clients.elasticsearch.core.SearchResponse;
import java.io.IOException;
import java.time.ZonedDateTime;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/** 이번 달 토큰 사용량을 ES 사용량 색인에서 합친다. 조회가 실패하면 실제 서비스처럼 0 으로 본다. */
@Component
public class TokenUsageQuery {

    private static final Logger log = LoggerFactory.getLogger(TokenUsageQuery.class);

    private final ElasticsearchClient client;

    public TokenUsageQuery(ElasticsearchClient client) {
        this.client = client;
    }

    /** serviceName 이 없으면 계정 것만으로 합친다. */
    public long usedThisMonth(long accountId, String serviceName) {
        ZonedDateTime start = ZonedDateTime.now().withDayOfMonth(1).truncatedTo(ChronoUnit.DAYS);
        List<Query> filters = new ArrayList<>();
        filters.add(Query.of(q -> q.term(t -> t.field("account_id").value(accountId))));
        if (serviceName != null) {
            filters.add(Query.of(q -> q.term(t -> t.field("modelServiceName").value(serviceName))));
        }
        filters.add(Query.of(q -> q.range(r -> r.date(d -> d.field("requestDate")
                .gte(start.toOffsetDateTime().toString()).lt(start.plusMonths(1).toOffsetDateTime().toString())))));
        try {
            SearchResponse<Void> response = client.search(s -> s.index(TokenUsage.INDEX).size(0)
                    .query(q -> q.bool(b -> b.filter(filters)))
                    .aggregations("total_tokens", a -> a.sum(sum -> sum.field("totalTokens"))), Void.class);
            Double total = response.aggregations().get("total_tokens").sum().value();
            return total == null ? 0L : total.longValue();
        } catch (IOException | RuntimeException e) {
            log.warn("토큰 사용량 조회 실패, 0 으로 본다 accountId={}: {}", accountId, e.toString());
            return 0L;
        }
    }
}
