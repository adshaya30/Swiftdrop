# SwiftDrop AI Delivery Assistant (SRS 11)

A read-only assistant for SwiftDrop. It answers questions about parcel tracking, delivery prices, service areas and how to use the website, using four tools that call the existing SwiftDrop services. The same tools are offered to AI clients as an MCP server.

| | |
| :--- | :--- |
| Runtime | Python 3.12, FastAPI, Uvicorn (`uvicorn app.main:create_app --factory`) |
| Container | `swiftdrop/ai-assistant:1.0.0`, port 8000, not published: reach it through the gateway |
| Chat | `POST /api/v1/assistant/chat` (FR-AI-001) |
| MCP | `POST /mcp`, Streamable HTTP, stateless, JSON responses (FR-AI-009) |
| Health | `GET /health` → `{"status":"UP","provider":"mock","providerConfigured":true}` |

For running it, the key, cost control and the MCP Inspector, see the "AI Delivery Assistant" section of the [root README](../../README.md#12-ai-delivery-assistant-srs-11).

## Layout

| Path | What it holds |
| :--- | :--- |
| `app/main.py` | App factory, lifespan, `/health`, middleware order |
| `app/config.py` | Settings from the environment (SRS 9.2), validated at startup (FR-AI-011) |
| `app/chat.py` | Chat endpoint, request validation, 30 s budget, 503 mapping |
| `app/orchestrator.py` | Tool-use loop (FR-AI-002), history trimming, iteration cap |
| `app/prompts.py` | System prompt (FR-AI-003, 004, 005, 006, 012) and tool-result wrapping |
| `app/llm/` | `AnthropicLlmClient` and the deterministic `MockLlmClient` |
| `app/tools/` | Shared tool registry and the four SRS 11.3 tools |
| `app/clients.py` | HTTP clients for tracking, pricing and parcel services; refuses any write call |
| `app/mcp_server.py` | MCP endpoint over the same registry |
| `app/errors.py`, `app/middleware.py`, `app/logging_setup.py`, `app/context.py` | Problem Details, 16 KB body limit, JSON logs without message contents, request ids |

## Tools (SRS 11.3)

| Tool | Calls | Login |
| :--- | :--- | :--- |
| `track_parcel` | `GET /api/v1/public/tracking/{trackingNumber}` (tracking-service) | No |
| `get_delivery_quote` | `GET /api/v1/public/districts`, then `POST /api/v1/public/quotes` (pricing-service, read-only) | No |
| `list_service_districts` | `GET /api/v1/public/districts` (pricing-service) | No |
| `list_my_parcels` | `GET /api/v1/customer/parcels` (parcel-service) with the caller's `Authorization` header | Customer |

No tool can change data. `ServiceClients` allows only GET, plus POST to the quote path, and `test_every_tool_call_is_a_get_or_the_public_quote_post` and `test_clients_refuse_any_write_call` enforce it.

## Tests

```bash
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
pytest --cov=app --cov-report=term-missing --cov-fail-under=70
```

The services are mocked with `respx`, the Anthropic SDK with an `httpx2.MockTransport`, and the MCP test uses the official `mcp.Client` against the app in-process. No key, network or running service is needed. Each test carries `@pytest.mark.req("<ID>")`.

Last run: 174 passed, 96 % line coverage (Python 3.12.16 in `python:3.12-slim`, and Python 3.13 locally).

## Requirement to test mapping

Service tests are in `tests/`. The widget tests (FR-AI-010) are in `frontend/src/__tests__/TST-040-assistant-widget.test.jsx`, and the gateway tests (FR-AI-007 timeout and rate limit, FR-AI-008 when the service is down) are in `backend/api-gateway/src/test/java/com/swiftdrop/gateway/config/GatewayConfigurationTests.java`.

| Requirement | What is checked | Tests |
| :--- | :--- | :--- |
| FR-AI-001 | Request shape: 1-10 messages, 1-500 chars, last from user, unknown fields rejected; `{reply, usedTools}` | `test_chat_endpoint::test_chat_returns_reply_and_used_tools`, `test_ten_messages_of_500_chars_are_accepted`, `test_invalid_bodies_are_400_validation_error`, `test_invalid_json_is_400` |
| FR-AI-002 | Tools are the only facts; loop, iteration cap, tool errors as `is_error`; tool outputs | `test_orchestrator::test_iteration_cap_returns_could_not_complete`, `test_tool_error_reaches_the_model_as_text_with_is_error`, `test_used_tools_are_unique_and_in_first_use_order`; `test_tools::test_unknown_tool_and_invalid_arguments_are_tool_errors`, `test_handler_exception_becomes_neutral_text_without_internals`, `test_track_parcel_success_with_utc_and_colombo_times`; `test_formatting::test_format_time_*`, `test_status_label_*` |
| FR-AI-003 | Grounding rules in the system prompt | `test_orchestrator::test_system_prompt_contains_required_rules` |
| FR-AI-004 | Quotes: ask for missing origin, destination or weight; assume SMALL and say so; weight limit; district names | `test_orchestrator::test_flow_11_4_asks_origin_then_quotes_650`, `test_missing_weight_is_asked`, `test_weight_answer_and_explicit_size`, `test_weight_above_limit_tells_the_user_the_limit`; `test_tools::test_quote_*`, `test_list_service_districts_returns_zones_sizes_and_max_weight` |
| FR-AI-005 | Scope, read-only, prompt injection in tool data | `test_orchestrator::test_create_request_is_declined_with_the_page`, `test_injection_inside_a_tool_result_is_wrapped_as_data_and_not_obeyed`, `test_wrap_tool_result_escapes_the_closing_tag`; `test_tools::test_clients_refuse_any_write_call`, `test_every_tool_call_is_a_get_or_the_public_quote_post` |
| FR-AI-006 | Privacy: own parcels only with the user's token, PII-free projection, nothing sensitive logged | `test_tools::test_my_parcels_*`, `test_tool_calls_are_recorded_for_the_request_log`; `test_orchestrator::test_anonymous_my_parcels_explains_login`; `test_chat_endpoint::test_message_content_reply_and_token_are_never_logged`, `test_unknown_paths_are_not_logged_verbatim` |
| FR-AI-007 | 16 KB body limit (413), 4,000-char tool results, 30 s budget; gateway 45 s route timeout and rate limit | `test_chat_endpoint::test_body_over_16kb_*`, `test_request_budget_exceeded_is_503`; `test_app_skeleton::test_body_over_16kb_is_rejected_by_content_length`; `test_mcp::test_mcp_body_over_16kb_is_413`; `test_tools::test_truncation_at_4000_chars_with_marker`, `test_registry_truncates_long_tool_results`; gateway `AssistantRoute.*`, `AssistantDown.assistantDownAndRateLimited` |
| FR-AI-008 | Provider failure is 503 ASSISTANT_UNAVAILABLE without provider text; gateway 503 when the service is down | `test_chat_endpoint::test_provider_error_is_503_without_provider_text`; `test_orchestrator::test_anthropic_http_errors_become_llm_unavailable`, `test_anthropic_connection_errors_become_llm_unavailable`; gateway `AssistantDown.assistantDownAndRateLimited` |
| FR-AI-009 | MCP at `/mcp`: four tools, schemas, `is_error`, bearer forwarding, Origin check, shared registry | `test_mcp::*`; `test_tools::test_registry_exposes_exactly_the_four_srs_tools` |
| FR-AI-010 | Chat widget | `frontend/src/__tests__/TST-040-assistant-widget.test.jsx` (`TST-040 FR-AI-010 AI assistant chat widget`, 20 tests) |
| FR-AI-011 | Provider and model config; no key means start and 503; `/health` without the key | `test_app_skeleton::test_defaults_match_srs_9_2`, `test_invalid_configuration_fails_fast`, `test_invalid_provider_fails_app_startup`, `test_key_is_not_in_settings_repr`, `test_health_*`; `test_chat_endpoint::test_anthropic_without_key_starts_and_chat_is_503`; `test_orchestrator::test_anthropic_client_sends_the_pinned_model_limits_and_tools`, `test_anthropic_without_key_is_unavailable_without_calling_out` |
| FR-AI-012 | Answer language rule; prices as "LKR amount" | `test_orchestrator::test_system_prompt_contains_required_rules`; `test_formatting::test_format_lkr_*`; `test_tools::test_quote_success_assumes_small_and_formats_lkr` |
| FR-AI-013 / TST-041 | Tool handlers with mocked services, orchestrator loop with `MockLlmClient`, validation, guardrails, MCP integration test, coverage ≥ 70 % | The whole `tests/` suite; CI job `ai-assistant` runs `pytest --cov=app --cov-fail-under=70` |
| AT-33 | Where is my parcel; 2 kg to Kandy asks the origin, then LKR 650.00 assuming small; cancel declined with guidance; unrelated question declined; logged-in customer lists parcels | `test_orchestrator::test_where_is_my_parcel_returns_the_status`, `test_where_is_without_number_asks_for_the_tracking_number`, `test_flow_11_4_asks_origin_then_quotes_650`, `test_cancel_request_is_declined_with_guidance`, `test_off_topic_is_declined`, `test_logged_in_customer_lists_parcels` |
| AT-34 | An MCP client connects to `/mcp`, lists the four tools and calls `track_parcel` | `test_mcp::test_mcp_client_initializes_lists_four_tools_and_tracks` (official `mcp.Client`, legacy and auto protocol modes) |

`test_x_*` means every test in that module whose name starts with `test_x_`.
