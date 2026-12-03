# Build context: backend/ (DEP-001, SRS 9.1)
FROM eclipse-temurin:21-jdk-alpine AS build
WORKDIR /workspace
COPY mvnw pom.xml ./
COPY .mvn/ .mvn/
COPY common-core/ common-core/
COPY common-lib/ common-lib/
COPY auth-service/ auth-service/
# Sibling POMs required by the reactor (sources not needed)
COPY api-gateway/pom.xml api-gateway/pom.xml
COPY delivery-service/pom.xml delivery-service/pom.xml
COPY notification-service/pom.xml notification-service/pom.xml
COPY parcel-service/pom.xml parcel-service/pom.xml
COPY pricing-service/pom.xml pricing-service/pom.xml
COPY tracking-service/pom.xml tracking-service/pom.xml
RUN sh ./mvnw -B -pl auth-service -am -DskipTests package

FROM eclipse-temurin:21-jre-alpine AS runtime
ENV TZ=UTC

RUN apk add --no-cache wget tzdata \
    && cp /usr/share/zoneinfo/UTC /etc/localtime \
    && echo "UTC" > /etc/timezone \
    && addgroup -S -g 10001 app \
    && adduser -S -u 10001 -G app app

WORKDIR /app
COPY --from=build --chown=app:app /workspace/auth-service/target/auth-service-1.0.0.jar app.jar
USER app

EXPOSE 8081

HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=5 \
  CMD wget --spider -q http://localhost:8081/actuator/health/readiness || exit 1

ENTRYPOINT ["java", "-Duser.timezone=UTC", "-jar", "/app/app.jar"]
