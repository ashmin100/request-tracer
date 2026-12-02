package dev.reqtrace.demo.chat;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** 질문 속 개인정보(휴대전화·메일)를 자리표시로 바꾸고, 답에서 되돌린다. */
final class PiiMasker {

    private static final List<Pattern> PATTERNS = List.of(
            Pattern.compile("(?<!\\d)01[016789]-\\d{3,4}-\\d{4}(?!\\d)"),
            Pattern.compile("[\\w.+-]+@[\\w-]+\\.[\\w.-]+"));

    private PiiMasker() {
    }

    /** originals 는 자리표시 → 원래 값. */
    record Masked(String text, Map<String, String> originals) {
    }

    static Masked mask(String text) {
        Map<String, String> originals = new LinkedHashMap<>();
        String masked = text;
        for (Pattern pattern : PATTERNS) {
            Matcher m = pattern.matcher(masked);
            StringBuilder out = new StringBuilder();
            while (m.find()) {
                String token = "[PII_" + (originals.size() + 1) + "]";
                originals.put(token, m.group());
                m.appendReplacement(out, Matcher.quoteReplacement(token));
            }
            m.appendTail(out);
            masked = out.toString();
        }
        return new Masked(masked, originals);
    }

    static String unmask(String text, Map<String, String> originals) {
        if (text == null || originals == null) {
            return text;
        }
        String out = text;
        for (Map.Entry<String, String> e : originals.entrySet()) {
            out = out.replace(e.getKey(), e.getValue());
        }
        return out;
    }
}
