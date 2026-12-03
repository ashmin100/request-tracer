package dev.reqtrace.demo.chat;

import java.time.Duration;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.LongSupplier;

/** 만료 시간이 있는 메모리 캐시. 실제 서비스가 Redis 를 쓰는 자리(채팅방·마스킹·사용량)를 대신한다. */
public class TtlCache<K, V> {

    private record Entry<V>(V value, long expiresAt) {
    }

    private final Map<K, Entry<V>> entries = new ConcurrentHashMap<>();
    private final LongSupplier clockMillis;

    public TtlCache(LongSupplier clockMillis) {
        this.clockMillis = clockMillis;
    }

    public TtlCache() {
        this(System::currentTimeMillis);
    }

    public void put(K key, V value, Duration ttl) {
        entries.put(key, new Entry<>(value, clockMillis.getAsLong() + ttl.toMillis()));
    }

    public V get(K key) {
        Entry<V> entry = entries.get(key);
        if (entry == null) {
            return null;
        }
        if (clockMillis.getAsLong() >= entry.expiresAt()) {
            entries.remove(key, entry);
            return null;
        }
        return entry.value();
    }

    public void remove(K key) {
        entries.remove(key);
    }
}
