package com.swiftdrop.gateway.config;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.autoconfigure.web.reactive.AutoConfigureWebTestClient;
import org.springframework.cloud.gateway.route.Route;
import org.springframework.cloud.gateway.route.RouteLocator;
import org.springframework.http.MediaType;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.TestPropertySource;
import org.springframework.test.web.reactive.server.WebTestClient;
import reactor.core.publisher.Mono;
import reactor.netty.DisposableServer;
import reactor.netty.http.server.HttpServer;
import org.springframework.core.io.buffer.DefaultDataBufferFactory;
import org.springframework.http.HttpStatus;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.server.WebFilter;
import org.springframework.web.server.WebFilterChain;
import reactor.core.publisher.Flux;
import reactor.test.StepVerifier;

class GatewayConfigurationTests {

    @Test
    @DisplayName("TST-GW-035 chunked bodies are counted while they stream")
    void chunkedBodiesCannotBypassDefaultLimit() {
        Flux<org.springframework.core.io.buffer.DataBuffer> chunks = Flux.range(0, 17)
                .map(ignored -> DefaultDataBufferFactory.sharedInstance.wrap(new byte[64 * 1024]));
        MockServerHttpRequest request = MockServerHttpRequest.post("/api/v1/customer/parcels").body(chunks);
        MockServerWebExchange exchange = MockServerWebExchange.from(request);
        WebFilter filter = new GatewayConfiguration().requestBodyLimitFilter();
        WebFilterChain chain = filteredExchange -> filteredExchange.getRequest().getBody().then();

        StepVerifier.create(filter.filter(exchange, chain))
                .expectErrorSatisfies(error -> {
                    assertThat(error).isInstanceOf(ResponseStatusException.class);
                    assertThat(((ResponseStatusException) error).getStatusCode()).isEqualTo(HttpStatus.PAYLOAD_TOO_LARGE);
                })
                .verify();
    }

    @Test
    @DisplayName("TST-GW-035 courier status route gets the 11 MiB limit")
    void courierStatusRouteUsesExtendedContentLengthLimit() {
        MockServerHttpRequest request = MockServerHttpRequest.post("/api/v1/courier/deliveries/123/status")
                .header("Content-Length", String.valueOf(11L * 1024L * 1024L + 1L))
                .build();
        MockServerWebExchange exchange = MockServerWebExchange.from(request);
        WebFilter filter = new GatewayConfiguration().requestBodyLimitFilter();

        StepVerifier.create(filter.filter(exchange, filteredExchange -> reactor.core.publisher.Mono.empty()))
                .expectComplete()
                .verify();
        assertThat(exchange.getResponse().getStatusCode()).isEqualTo(HttpStatus.PAYLOAD_TOO_LARGE);
    }

    /** FR-AI-007 / FR-AI-008 / SRS 3.7: the assistant route (bonus, SRS 11). */
    @Nested
    @SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
    @AutoConfigureWebTestClient
    @ActiveProfiles("dev")
    @TestPropertySource(properties = {
            "PUBLIC_BASE_URL=http://localhost:8080",
            "RATE_LIMIT_ENABLED=false",
            "management.server.port=0",
            // Shorter global timeout so the test proves the assistant route overrides it.
            "spring.cloud.gateway.server.webflux.httpclient.response-timeout=1s"
    })
    class AssistantRoute {

        private static final DisposableServer SLOW_UPSTREAM = HttpServer.create()
                .port(0)
                .handle((request, response) -> response
                        .header("Content-Type", "application/json")
                        .sendString(Mono.delay(Duration.ofMillis(2500)).thenReturn("{\"reply\":\"slow\",\"usedTools\":[]}")))
                .bindNow();

        @DynamicPropertySource
        static void upstreams(DynamicPropertyRegistry registry) {
            String slow = "http://localhost:" + SLOW_UPSTREAM.port();
            registry.add("AI_ASSISTANT_URL", () -> slow);
            registry.add("NOTIFICATION_SERVICE_URL", () -> slow);
        }

        @AfterAll
        static void stopUpstream() {
            SLOW_UPSTREAM.disposeNow();
        }

        @Autowired
        private RouteLocator routeLocator;

        @Autowired
        private WebTestClient webTestClient;

        private Route assistantRoute() {
            Route route = routeLocator.getRoutes().filter(r -> "assistant".equals(r.getId())).blockFirst();
            assertThat(route).isNotNull();
            return route;
        }

        private String matchingRouteId(String path) {
            MockServerWebExchange exchange = MockServerWebExchange.from(MockServerHttpRequest.post(path).build());
            return routeLocator.getRoutes()
                    .filterWhen(route -> route.getPredicate().apply(exchange))
                    .map(Route::getId)
                    .blockFirst();
        }

        @Test
        @DisplayName("FR-AI-007 assistant paths match the assistant route")
        void assistantPathsMatch() {
            for (String path : List.of("/api/v1/assistant", "/api/v1/assistant/chat", "/mcp")) {
                assertThat(matchingRouteId(path)).as(path).isEqualTo("assistant");
            }
            assertThat(matchingRouteId("/mcp/extra")).isNotEqualTo("assistant");
        }

        @Test
        @DisplayName("FR-AI-007 assistant route has its own 45 s response timeout")
        void assistantRouteHasLongerResponseTimeout() {
            assertThat(assistantRoute().getMetadata()).containsEntry("response-timeout", 45_000);
            Route parcel = routeLocator.getRoutes().filter(r -> "parcel".equals(r.getId())).blockFirst();
            assertThat(parcel).isNotNull();
            assertThat(parcel.getMetadata()).doesNotContainKey("response-timeout");
        }

        @Test
        @DisplayName("FR-AI-007 a slow assistant answer is not cut off by the global timeout")
        void slowAssistantAnswerPassesWhileOtherRoutesTimeOut() {
            webTestClient.mutate().responseTimeout(Duration.ofSeconds(20)).build()
                    .post().uri("/api/v1/assistant/chat")
                    .contentType(MediaType.APPLICATION_JSON)
                    .bodyValue("{\"messages\":[{\"role\":\"user\",\"content\":\"hi\"}]}")
                    .exchange()
                    .expectStatus().isOk()
                    .expectBody().jsonPath("$.reply").isEqualTo("slow");

            webTestClient.mutate().responseTimeout(Duration.ofSeconds(20)).build()
                    .get().uri("/api/v1/merchant/webhook")
                    .exchange()
                    .expectStatus().is5xxServerError();
        }
    }

    @Nested
    @SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
    @AutoConfigureWebTestClient
    @ActiveProfiles("dev")
    @TestPropertySource(properties = {
            "PUBLIC_BASE_URL=http://localhost:8080",
            "RATE_LIMIT_ENABLED=true",
            "management.server.port=0",
            // Nothing listens on port 1: connection refused, like a stopped container.
            "AI_ASSISTANT_URL=http://127.0.0.1:1"
    })
    class AssistantDown {

        @Autowired
        private WebTestClient webTestClient;

        private WebTestClient.ResponseSpec chat() {
            return webTestClient.post().uri("/api/v1/assistant/chat")
                    .contentType(MediaType.APPLICATION_JSON)
                    .bodyValue("{\"messages\":[{\"role\":\"user\",\"content\":\"hi\"}]}")
                    .exchange();
        }

        @Test
        @DisplayName("FR-AI-008 assistant down gives 503 ASSISTANT_UNAVAILABLE, then the 5 burst / 10 per minute bucket gives 429")
        void assistantDownAndRateLimited() {
            for (int i = 0; i < 5; i++) {
                chat().expectStatus().isEqualTo(HttpStatus.SERVICE_UNAVAILABLE)
                        .expectHeader().contentTypeCompatibleWith(MediaType.APPLICATION_PROBLEM_JSON)
                        .expectBody()
                        .jsonPath("$.code").isEqualTo("ASSISTANT_UNAVAILABLE")
                        .jsonPath("$.status").isEqualTo(503);
            }
            // /mcp shares the assistant bucket.
            webTestClient.post().uri("/mcp").contentType(MediaType.APPLICATION_JSON).bodyValue("{}")
                    .exchange()
                    .expectStatus().isEqualTo(HttpStatus.TOO_MANY_REQUESTS)
                    .expectHeader().exists("Retry-After")
                    .expectBody().jsonPath("$.code").isEqualTo("RATE_LIMITED");
            // Other API paths use their own bucket.
            webTestClient.get().uri("/api/does-not-exist").exchange().expectStatus().isNotFound();
        }
    }
}
