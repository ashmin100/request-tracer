package dev.reqtrace.demo.chat;

import java.util.Arrays;
import java.util.List;

/** 금지어 검사. 목록은 쉼표로 나눈 문자열(정책 값)이다. */
final class ForbiddenWords {

    private ForbiddenWords() {
    }

    static List<String> find(String text, String csv) {
        if (text == null || csv == null) {
            return List.of();
        }
        return Arrays.stream(csv.split(","))
                .map(String::trim)
                .filter(word -> !word.isEmpty() && text.contains(word))
                .distinct()
                .toList();
    }
}
