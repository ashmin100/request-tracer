#!/usr/bin/env bash
# 시연에 필요한 바이너리를 .tools/ 에만 받는다(시스템 설치 없음). 이미 있으면 건너뛴다.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TOOLS="$ROOT/.tools"
mkdir -p "$TOOLS"
cd "$TOOLS"

JAEGER_VERSION=2.23.0
OTELCOL_VERSION=0.166.0
JAVAAGENT_VERSION=2.34.0
JDK_FEATURE=21

# 내려받은 뒤 공개된 sha256 값과 맞춰 본다.
check_sha256() { # <파일> <기대값>
  echo "$2  $1" | sha256sum -c -
}

if [ ! -x "jaeger-$JAEGER_VERSION/jaeger" ]; then
  f="jaeger-$JAEGER_VERSION-linux-amd64.tar.gz"
  base="https://github.com/jaegertracing/jaeger/releases/download/v$JAEGER_VERSION"
  curl -fsSL -o "$f" "$base/$f"
  sums="jaeger-$JAEGER_VERSION.sha256sum.txt"
  curl -fsSL -o "$sums" "$base/$sums"
  check_sha256 "$f" "$(grep -E "[ *]$f\$" "$sums" | awk '{print $1}')"
  mkdir -p "jaeger-$JAEGER_VERSION"
  tar -xzf "$f" -C "jaeger-$JAEGER_VERSION" --strip-components=1
fi

if [ ! -x "otelcol-$OTELCOL_VERSION/otelcol-contrib" ]; then
  f="otelcol-contrib_${OTELCOL_VERSION}_linux_amd64.tar.gz"
  base="https://github.com/open-telemetry/opentelemetry-collector-releases/releases/download/v$OTELCOL_VERSION"
  curl -fsSL -o "$f" "$base/$f"
  check_sha256 "$f" "$(curl -fsSL "$base/$f.sha256" | awk '{print $1}')"
  mkdir -p "otelcol-$OTELCOL_VERSION"
  tar -xzf "$f" -C "otelcol-$OTELCOL_VERSION"
fi

if [ ! -f "opentelemetry-javaagent-$JAVAAGENT_VERSION.jar" ]; then
  f="opentelemetry-javaagent-$JAVAAGENT_VERSION.jar"
  curl -fsSL -o "$f" \
    "https://github.com/open-telemetry/opentelemetry-java-instrumentation/releases/download/v$JAVAAGENT_VERSION/opentelemetry-javaagent.jar"
  sha="$(curl -fsSL "https://repo1.maven.org/maven2/io/opentelemetry/javaagent/opentelemetry-javaagent/$JAVAAGENT_VERSION/opentelemetry-javaagent-$JAVAAGENT_VERSION.jar.sha256" | awk '{print $1}')"
  check_sha256 "$f" "$sha"
fi

if [ ! -x jdk-$JDK_FEATURE/bin/java ]; then
  api="https://api.adoptium.net/v3"
  f="temurin-jdk-$JDK_FEATURE.tar.gz"
  curl -fsSL -o "$f" "$api/binary/latest/$JDK_FEATURE/ga/linux/x64/jdk/hotspot/normal/eclipse"
  sha="$(curl -fsSL "$api/assets/latest/$JDK_FEATURE/hotspot?os=linux&architecture=x64&image_type=jdk" \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["binary"]["package"]["checksum"])')"
  check_sha256 "$f" "$sha"
  mkdir -p "jdk-$JDK_FEATURE"
  tar -xzf "$f" -C "jdk-$JDK_FEATURE" --strip-components=1
fi

echo "준비 완료: $TOOLS"
