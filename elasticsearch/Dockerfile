FROM maven:3.9-eclipse-temurin-21 AS builder

ARG ES_VERSION=9.5.7

RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /build
RUN git clone --depth 1 https://github.com/allegro/elasticsearch-analysis-morfologik.git .

RUN mvn clean package \
    -Delasticsearch.version=${ES_VERSION} \
    -Dmaven.compiler.release=21 \
    -DskipTests

RUN find /build/target -maxdepth 2 -name "elasticsearch-analysis-morfologik-*.zip" -exec cp {} /tmp/morfologik.zip \;

FROM docker.elastic.co/elasticsearch/elasticsearch:9.5.7

COPY --chown=elasticsearch:elasticsearch --from=builder /tmp/morfologik.zip /tmp/morfologik.zip

RUN bin/elasticsearch-plugin install --batch file:///tmp/morfologik.zip \
    && rm -f /tmp/morfologik.zip