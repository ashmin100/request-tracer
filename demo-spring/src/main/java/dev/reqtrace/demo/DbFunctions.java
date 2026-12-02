package dev.reqtrace.demo;

/** H2 에 등록하는 함수. schema.sql 의 SLEEP_MS 별칭이 부른다. */
public final class DbFunctions {
    private DbFunctions() {
    }

    public static int sleepMs(long millis) throws InterruptedException {
        if (millis > 0) {
            Thread.sleep(millis);
        }
        return 0;
    }
}
