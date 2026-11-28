import asyncio
from contextlib import asynccontextmanager
import json
from types import SimpleNamespace

from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fastmcp import FastMCP
import httpx
from langchain.mcp import MCPAdapter
import pytest
from pydantic import BaseModel
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

import api.mcp_settings as mcp_settings
import api.news as news_api
import api.settings as settings_api
import database.configuration as configuration
import services.mcp_remote as mcp_remote


class PriceRow(BaseModel):
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: int


class HistoryResult(BaseModel):
    symbol: str
    currency: str
    prices: list[PriceRow]


class SymbolMatch(BaseModel):
    symbol: str
    name: str = ""
    type: str = ""
    region: str = ""


class SymbolResult(BaseModel):
    matches: list[SymbolMatch]


class NewsArticle(BaseModel):
    id: str = ""
    title: str
    url: str
    description: str = ""
    published_at: str
    source: str = ""


class NewsResult(BaseModel):
    articles: list[NewsArticle]


class AlternativePriceRow(BaseModel):
    day: str
    closing_price: float
    traded_units: int


class AlternativeHistoryResult(BaseModel):
    candles: list[AlternativePriceRow]


class ProtocolMock:
    """Run the LangChain MCP adapter against an in-memory MCP server."""

    def __init__(self):
        self.calls = []
        self.server = FastMCP("deterministic-mcp-mock")

        @self.server.tool
        async def prices(symbol: str) -> HistoryResult:
            self.calls.append(("prices", {"symbol": symbol}))
            return HistoryResult(
                symbol=symbol,
                currency="USD",
                prices=[PriceRow(
                    date="2026-10-30",
                    open=9.0,
                    high=12.0,
                    low=8.5,
                    close=11.0,
                    volume=100,
                )],
            )

        @self.server.tool
        async def alternate_prices(ticker: str, interval: str) -> AlternativeHistoryResult:
            self.calls.append(("alternate_prices", {"ticker": ticker, "interval": interval}))
            return AlternativeHistoryResult(candles=[AlternativePriceRow(
                day="2026-10-30",
                closing_price=11.0,
                traded_units=100,
            )])

        @self.server.tool
        async def symbols(query: str, limit: int) -> SymbolResult:
            self.calls.append(("symbols", {"query": query, "limit": limit}))
            return SymbolResult(matches=[SymbolMatch(
                symbol="ACME",
                name="Acme",
                type="Equity",
                region="US",
            )])

        @self.server.tool
        async def headlines(
            query: str,
            published_after: str,
            published_before: str,
            limit: int,
        ) -> NewsResult:
            self.calls.append(("headlines", {
                "query": query,
                "published_after": published_after,
                "published_before": published_before,
                "limit": limit,
            }))
            return NewsResult(articles=[NewsArticle(
                id="article-1",
                title="Public company update",
                url="https://news.example/article",
                description="A bounded test article",
                published_at="2026-10-30T12:00:00Z",
                source="News Example",
            )])

    @asynccontextmanager
    async def adapter(self, _server):
        async with MCPAdapter(self.server) as adapter:
            yield adapter


async def _no_direct_path(_role, _arguments):
    return None


class DeterministicRoleLLM:
    """Deterministic chat-model stub that exercises tool planning and formatting."""

    def __init__(self):
        self.bound_names = []

    def bind_tools(self, tools):
        self.bound_names.append([tool.name for tool in tools])
        return self

    async def ainvoke(self, messages):
        system = messages[0].content
        role = next(role for role in mcp_remote.ROLES if f"`{role}`" in system)
        request = json.loads(messages[1].content)
        if any(isinstance(message, mcp_remote.ToolMessage) for message in messages):
            if role == "market_history":
                result = {
                    "currency": "USD",
                    "prices": [{
                        "date": "2026-10-30",
                        "open": 9,
                        "high": 12,
                        "low": 8.5,
                        "close": 11,
                        "volume": 100,
                    }],
                }
            elif role == "market_search":
                result = {"matches": [{"symbol": "ACME", "name": "Acme", "type": "Equity", "region": "US"}]}
            else:
                result = {"articles": [{
                    "id": "article-1",
                    "title": "Public company update",
                    "url": "https://news.example/article",
                    "description": "A bounded test article",
                    "published_at": "2026-10-30T12:00:00Z",
                    "source": "News Example",
                }]}
            return SimpleNamespace(content=json.dumps(result))

        if role == "market_history":
            arguments = {"symbol": request["symbol"]}
        elif role == "market_search":
            arguments = {"query": request["query"], "limit": request["limit"]}
        else:
            subject = request.get("symbol", request.get("industry", request.get("query")))
            arguments = {
                "query": subject,
                "published_after": request["published_after"],
                "published_before": request["published_before"],
                "limit": request["limit"],
            }
        return SimpleNamespace(tool_calls=[{
            "name": "assigned_tool_0",
            "args": arguments,
            "id": "tool-call-1",
        }])


class NonContractSchemaLLM:
    def __init__(self):
        self.tools = []

    def bind_tools(self, tools):
        self.tools = tools
        return self

    async def ainvoke(self, messages):
        if any(isinstance(message, mcp_remote.ToolMessage) for message in messages):
            return SimpleNamespace(content=json.dumps({
                "currency": "USD",
                "prices": [{
                    "date": "2026-10-30",
                    "open": 9,
                    "high": 12,
                    "low": 8,
                    "close": 11,
                    "volume": 100,
                }],
            }))
        return SimpleNamespace(tool_calls=[{
            "name": "assigned_tool_0",
            "args": {"ticker": "ACME", "interval": "daily"},
            "id": "tool-call-odd-schema",
        }])


@pytest.fixture
def protocol_mock(monkeypatch):
    mock = ProtocolMock()
    monkeypatch.setattr(mcp_remote, "_open_adapter", mock.adapter)
    monkeypatch.setattr(
        mcp_remote,
        "get_setting",
        lambda _key, _default=None: {
            "servers": [{
                "id": "server",
                "name": "mock",
                "url": "https://mcp.example/mcp",
                "token": "test-token",
                "enabled": True,
                "assignments": {
                    "market_history": "prices",
                    "market_search": "symbols",
                    "stock_news": "headlines",
                    "industry_news": "headlines",
                    "general_news": "headlines",
                },
            }],
        },
    )
    return mock


def test_each_role_uses_assigned_tool_and_llm_shapes_provider_result(protocol_mock, monkeypatch):
    llm = DeterministicRoleLLM()
    monkeypatch.setattr(mcp_remote, "get_llm", lambda: llm)
    provider = mcp_remote.MCPMarketDataProvider()

    history = provider.get_historical_stock_data("ACME")
    matches = provider.search_symbols("Acme", limit=3)
    stock_articles = mcp_remote.get_news("stock_news", "ACME", "2026-10-01", "2026-10-30", 5)
    industry_articles = mcp_remote.get_news("industry_news", "technology", "2026-10-01", "2026-10-30", 5)
    articles = mcp_remote.get_news("general_news", "interest rates", "2026-10-01", "2026-10-30", 5)

    assert history["2026-10-30"]["close"] == 11.0
    assert history["2026-10-30"]["date"] == "2026-10-30"
    assert matches[0]["symbol"] == "ACME"
    assert stock_articles["articles"][0]["title"] == "Public company update"
    assert industry_articles["articles"][0]["title"] == "Public company update"
    assert articles["articles"][0]["title"] == "Public company update"
    # market_history and market_search are answered directly from the tool rows (no LLM);
    # the three news roles use the LLM.
    assert llm.bound_names == [["assigned_tool_0"]] * 3
    assert protocol_mock.calls == [
        ("prices", {"symbol": "ACME"}),
        ("symbols", {"query": "Acme", "limit": 3}),
        ("headlines", {
            "query": "ACME",
            "published_after": "2026-10-01",
            "published_before": "2026-10-30",
            "limit": 5,
        }),
        ("headlines", {
            "query": "technology",
            "published_after": "2026-10-01",
            "published_before": "2026-10-30",
            "limit": 5,
        }),
        ("headlines", {
            "query": "interest rates",
            "published_after": "2026-10-01",
            "published_before": "2026-10-30",
            "limit": 5,
        }),
    ]


def test_non_contract_tool_schemas_are_role_assignable_and_passed_to_llm(protocol_mock, monkeypatch):
    registry = {
        "servers": [{
            "id": "server",
            "name": "mock",
            "url": "https://mcp.example/mcp",
            "token": "test-token",
            "enabled": True,
            "assignments": {},
        }],
        "role_assignments": {
            "market_history": [{"server_id": "server", "tool": "alternate_prices"}],
        },
    }
    monkeypatch.setattr(mcp_remote, "get_setting", lambda _key, _default=None: registry)
    llm = NonContractSchemaLLM()
    monkeypatch.setattr(mcp_remote, "get_llm", lambda: llm)

    history = mcp_remote.MCPMarketDataProvider().get_historical_stock_data("ACME")

    bound_schema = llm.tools[0].args_schema
    assert set(bound_schema["properties"]) == {"ticker", "interval"}
    assert history["2026-10-30"]["close"] == 11.0
    assert protocol_mock.calls == [
        ("alternate_prices", {"ticker": "ACME", "interval": "daily"}),
    ]


def test_llm_cannot_call_discovered_but_unassigned_tools(protocol_mock, monkeypatch):
    registry = {
        "servers": [{
            "id": "server",
            "name": "mock",
            "url": "https://mcp.example/mcp",
            "token": "test-token",
            "enabled": True,
            "assignments": {},
        }],
        "role_assignments": {
            "market_history": [{"server_id": "server", "tool": "prices"}],
        },
    }
    monkeypatch.setattr(mcp_remote, "get_setting", lambda _key, _default=None: registry)
    # Exercise the LLM-mediated path (the direct path never lets the LLM pick a tool).
    monkeypatch.setattr(mcp_remote, "_direct_role", _no_direct_path)

    class UnassignedToolLLM:
        bound_names = []

        def bind_tools(self, tools):
            self.bound_names = [tool.name for tool in tools]
            return self

        async def ainvoke(self, _messages):
            return SimpleNamespace(tool_calls=[{
                "name": "symbols",
                "args": {"query": "ACME", "limit": 1},
                "id": "unassigned",
            }])

    llm = UnassignedToolLLM()
    monkeypatch.setattr(mcp_remote, "get_llm", lambda: llm)
    with pytest.raises(mcp_remote.MCPRemoteError, match="unassigned"):
        mcp_remote.MCPMarketDataProvider().get_historical_stock_data("ACME")

    assert llm.bound_names == ["assigned_tool_0"]
    assert protocol_mock.calls == []


def test_legacy_registry_migrates_in_memory_without_losing_role_assignments(monkeypatch):
    legacy = {
        "servers": [{
            "id": "legacy",
            "name": "Legacy provider",
            "url": "https://mcp.example/mcp",
            "token": "",
            "api_key": "",
            "enabled": True,
            "assignments": {"market_history": "prices", "general_news": "headlines"},
        }],
    }
    monkeypatch.setattr(mcp_remote, "get_setting", lambda _key, _default=None: legacy)

    registry = mcp_remote.read_registry()

    assert registry["role_assignments"] == {
        "market_history": [{"server_id": "legacy", "tool": "prices"}],
        "general_news": [{"server_id": "legacy", "tool": "headlines"}],
    }
    assert legacy["servers"][0]["assignments"] == {
        "market_history": "prices",
        "general_news": "headlines",
    }


def test_registry_rejects_duplicate_server_ids(monkeypatch):
    duplicate_id = "same-server"
    registry = {
        "servers": [
            {
                "id": duplicate_id,
                "name": "First server",
                "url": "https://first.example/mcp",
                "enabled": True,
                "assignments": {},
            },
            {
                "id": duplicate_id,
                "name": "Second server",
                "url": "https://second.example/mcp",
                "enabled": True,
                "assignments": {},
            },
        ],
    }
    monkeypatch.setattr(mcp_remote, "get_setting", lambda _key, _default=None: registry)

    with pytest.raises(mcp_remote.MCPConfigurationError, match="configuration is invalid"):
        mcp_remote.read_registry()


def test_role_tools_include_all_and_only_assigned_enabled_servers(monkeypatch):
    servers = [
        {"id": "disabled", "name": "Disabled", "url": "https://disabled.example/mcp", "enabled": False, "assignments": {}},
        {"id": "assigned", "name": "Assigned", "url": "https://assigned.example/mcp", "enabled": True, "assignments": {}},
        {"id": "other", "name": "Other", "url": "https://other.example/mcp", "enabled": True, "assignments": {}},
    ]
    registry = {
        "servers": servers,
        "role_assignments": {
            "market_history": [
                {"server_id": "disabled", "tool": "disabled_prices"},
                {"server_id": "assigned", "tool": "prices"},
            ],
        },
    }
    monkeypatch.setattr(mcp_remote, "get_setting", lambda _key, _default=None: registry)

    configured = mcp_remote._configured_assignments("market_history")
    assert [(server["id"], name) for server, name in configured] == [("assigned", "prices")]
    assert all(server["id"] != "other" for server, _name in configured)


def test_open_adapter_uses_langchain_transport_factory_for_streamable_http(monkeypatch):
    mock = ProtocolMock()
    app = mock.server.http_app(path="/mcp")
    queries = []

    async def capture_requests(scope, receive, send):
        if scope["type"] == "http":
            queries.append(scope["query_string"])
        await app(scope, receive, send)

    asgi_transport = mcp_remote.httpx2.ASGITransport(app=capture_requests)

    async def allow_test_endpoint(url):
        return url, "mcp.example", 443

    monkeypatch.setattr(mcp_remote, "validate_public_endpoint", allow_test_endpoint)
    monkeypatch.setattr(mcp_remote, "_PinnedHTTPSOnlyTransport", lambda _url: asgi_transport)

    async def verify():
        async with app.router.lifespan_context(app):
            async with mcp_remote._open_adapter({
                "url": "https://mcp.example/mcp",
                "token": "test-token",
                "api_key": "test+/key",
            }) as adapter:
                tools = await adapter.client.list_tools(cache_mode="never")
                result = await adapter.client.call_tool("prices", {"symbol": "ACME"})
        return tools, result

    tools, result = asyncio.run(verify())

    assert [tool.name for tool in tools] == ["prices", "alternate_prices", "symbols", "headlines"]
    assert result.structured_content["symbol"] == "ACME"
    assert mock.calls == [("prices", {"symbol": "ACME"})]
    assert queries
    assert all(query == b"apikey=test%2B%2Fkey" for query in queries)


def test_invalid_language_model_application_shapes_are_rejected():
    with pytest.raises(mcp_remote.MCPRemoteError):
        mcp_remote._shape_llm_result(
            "market_history",
            {"prices": [], "currency": "USD", "account": "private"},
            {"symbol": "ACME"},
        )
    with pytest.raises(mcp_remote.MCPRemoteError):
        mcp_remote._shape_llm_result(
            "general_news",
            {"articles": [{
                "title": "Unsafe link",
                "url": "http://127.0.0.1/private",
                "published_at": "2026-10-30T00:00:00Z",
            }]},
            {
                "query": "markets",
                "published_after": "2026-10-01",
                "published_before": "2026-10-30",
                "limit": 5,
            },
        )


def test_endpoint_validation_rejects_non_https_private_and_url_credentials():
    for endpoint in (
        "http://mcp.example/mcp",
        "https://user:pass@mcp.example/mcp",
        "https://mcp.example:444/mcp",
        "https://mcp.example/mcp?token=secret",
        "https://127.0.0.1/mcp",
        "https://localhost/mcp",
    ):
        with pytest.raises(mcp_remote.MCPConfigurationError):
            mcp_remote.validate_endpoint_url(endpoint)


def test_endpoint_validation_preserves_ipv6_literal_brackets():
    canonical, hostname, port = mcp_remote.validate_endpoint_url(
        "https://[2606:4700:4700::1111]/mcp"
    )

    assert canonical == "https://[2606:4700:4700::1111]/mcp"
    assert hostname == "2606:4700:4700::1111"
    assert port == 443


def test_http_transport_rejects_redirects_and_oversized_responses():
    class FakePool:
        def __init__(self, status, content, headers=()):
            self.status = status
            self.content = content
            self.headers = headers

        async def handle_async_request(self, _request):
            return mcp_remote.httpcore2.Response(
                self.status,
                headers=[(b"content-type", b"application/json"), *self.headers],
                content=self.content,
            )

        async def aclose(self):
            return None

    async def redirect():
        transport = mcp_remote._PinnedHTTPSOnlyTransport("https://mcp.example/mcp")
        transport._pool = FakePool(302, b"")
        request = mcp_remote.httpx2.Request("POST", "https://mcp.example/mcp")
        with pytest.raises(mcp_remote.httpx2.RemoteProtocolError):
            await transport.handle_async_request(request)

    async def oversized():
        transport = mcp_remote._PinnedHTTPSOnlyTransport("https://mcp.example/mcp")
        transport._pool = FakePool(200, b"x" * (mcp_remote.MAX_RESPONSE_BYTES + 1))
        request = mcp_remote.httpx2.Request("POST", "https://mcp.example/mcp")
        response = await transport.handle_async_request(request)
        with pytest.raises(mcp_remote.httpx2.RemoteProtocolError):
            await response.aread()

    async def compressed():
        transport = mcp_remote._PinnedHTTPSOnlyTransport("https://mcp.example/mcp")
        transport._pool = FakePool(
            200,
            b"compressed",
            headers=[(b"content-encoding", b"gzip")],
        )
        request = mcp_remote.httpx2.Request("POST", "https://mcp.example/mcp")
        with pytest.raises(
            mcp_remote.httpx2.RemoteProtocolError,
            match="Compressed MCP responses",
        ):
            await transport.handle_async_request(request)

    asyncio.run(redirect())
    asyncio.run(oversized())
    asyncio.run(compressed())


@pytest.mark.parametrize(
    ("method", "status", "expected_status"),
    [("DELETE", 501, 405), ("POST", 501, 501), ("DELETE", 500, 500)],
)
def test_http_transport_treats_unimplemented_session_termination_as_unsupported(
    method, status, expected_status
):
    class FakePool:
        async def handle_async_request(self, _request):
            return mcp_remote.httpcore2.Response(
                status,
                headers=[(b"content-type", b"application/json")],
                content=b"",
            )

        async def aclose(self):
            return None

    async def verify():
        transport = mcp_remote._PinnedHTTPSOnlyTransport("https://mcp.example/mcp")
        transport._pool = FakePool()
        response = await transport.handle_async_request(
            mcp_remote.httpx2.Request(method, "https://mcp.example/mcp")
        )
        try:
            return response.status_code
        finally:
            await response.aclose()
            await transport.aclose()

    assert asyncio.run(verify()) == expected_status


def test_dns_answer_set_rejects_private_address_even_with_public_answer(monkeypatch):
    async def mixed_dns(*_args, **_kwargs):
        return [
            (2, 1, 6, "", ("8.8.8.8", 443)),
            (2, 1, 6, "", ("127.0.0.1", 443)),
        ]

    monkeypatch.setattr(mcp_remote.anyio, "getaddrinfo", mixed_dns)
    with pytest.raises(mcp_remote.MCPConfigurationError, match="public IP"):
        asyncio.run(mcp_remote._public_addresses("mcp.example"))


def test_tcp_backend_connects_to_pinned_public_address(monkeypatch):
    connected = []

    class FakeBackend:
        async def connect_tcp(self, host, port, **_kwargs):
            connected.append((host, port))
            return object()

    backend = mcp_remote._PinnedPublicBackend("mcp.example", 443)
    backend.backend = FakeBackend()
    monkeypatch.setattr(mcp_remote, "_public_addresses", lambda *_args: _resolved_addresses())

    async def connect():
        return await backend.connect_tcp("mcp.example", 443)

    async def _resolved_addresses():
        return ["93.184.216.34"]

    asyncio.run(connect())
    assert connected == [("93.184.216.34", 443)]


@pytest.fixture
def mcp_settings_client(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    configuration.ConfigurationBase.metadata.create_all(engine)
    original_session_factory = configuration.ConfigurationSession
    original_engine = original_session_factory.kw["bind"]
    configuration.ConfigurationSession.configure(bind=engine)
    monkeypatch.setattr(configuration, "configuration_database_ready", True)
    monkeypatch.setattr(configuration, "SETTINGS_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    monkeypatch.setattr(settings_api, "TRUSTED_SETTINGS_ORIGINS", ("http://testserver",))

    async def public_url(url):
        return (url, "mcp.example", 443)

    monkeypatch.setattr(mcp_settings, "validate_public_endpoint", public_url)
    mock = ProtocolMock()
    monkeypatch.setattr(mcp_remote, "_open_adapter", mock.adapter)
    app = FastAPI()
    app.include_router(mcp_settings.router)
    app.include_router(news_api.router)
    with TestClient(app, headers={"Origin": "http://testserver"}) as client:
        yield client, engine, mock
    original_session_factory.configure(bind=original_engine)
    engine.dispose()


def test_mcp_settings_crud_masks_token_validates_assignments_and_shares_durable_registry(
    mcp_settings_client, monkeypatch
):
    client, engine, _mock = mcp_settings_client
    excessive_token = "secret-token-" * 500
    excessive = client.post(
        "/api/settings/mcp",
        json={"name": "Too large", "url": "https://mcp.example/mcp", "token": excessive_token},
    )
    assert excessive.status_code == 422
    assert excessive_token not in excessive.text

    excessive_api_key = "api-key-" * 600
    excessive_key = client.post(
        "/api/settings/mcp",
        json={
            "name": "Too large",
            "url": "https://mcp.example/mcp",
            "api_key": excessive_api_key,
        },
    )
    assert excessive_key.status_code == 422
    assert excessive_api_key not in excessive_key.text

    added = client.post(
        "/api/settings/mcp",
        json={
            "name": "Example",
            "url": "https://mcp.example/mcp",
            "token": "test-token",
            "api_key": "eodhd-secret-key",
        },
    )
    assert added.status_code == 200
    server = added.json()["servers"][0]
    assert server["token_configured"] is True
    assert server["api_key_configured"] is True
    assert server["test_status"] == "success"
    assert server["discovery_status"] == "success"
    assert {tool["name"] for tool in server["tools"]} == {
        "prices", "alternate_prices", "symbols", "headlines",
    }
    assert "test-token" not in json.dumps(added.json())
    assert "eodhd-secret-key" not in json.dumps(added.json())
    assert server["enabled"] is False
    persisted = mcp_remote.read_registry()["servers"][0]
    assert {
        "name", "description", "input_schema", "output_schema",
    } <= set(persisted["tools"][0])

    discovered = client.post(f"/api/settings/mcp/{server['id']}/discover")
    assert discovered.status_code == 200
    assert set(discovered.json()["tools"]) == {"prices", "alternate_prices", "symbols", "headlines"}

    non_contract_assignment = client.put(
        f"/api/settings/mcp/{server['id']}",
        json={"assignments": {"general_news": "symbols"}},
    )
    assert non_contract_assignment.status_code == 200
    assert non_contract_assignment.json()["servers"][0]["assignments"] == {
        "general_news": "symbols",
    }

    assigned = client.put(
        f"/api/settings/mcp/{server['id']}",
        json={
            "assignments": {"general_news": "headlines"},
            "enabled": True,
        },
    )
    assert assigned.status_code == 200
    assert assigned.json()["servers"][0]["assignments"] == {"general_news": "headlines"}
    with engine.connect() as connection:
        stored = connection.exec_driver_sql(
            "SELECT value FROM application_settings WHERE key = ?",
            (mcp_remote.REGISTRY_SETTING,),
        ).scalar_one()
    assert "test-token" not in str(stored)
    assert "eodhd-secret-key" not in str(stored)

    replaced = client.put(
        f"/api/settings/mcp/{server['id']}",
        json={"api_key": "replacement-key"},
    )
    assert replaced.status_code == 200
    assert replaced.json()["servers"][0]["api_key_configured"] is True
    cleared = client.put(
        f"/api/settings/mcp/{server['id']}",
        json={"clear_api_key": True},
    )
    assert cleared.status_code == 200
    monkeypatch.setattr(mcp_remote, "get_llm", DeterministicRoleLLM)
    assert cleared.json()["servers"][0]["api_key_configured"] is False
    search = client.get(
        "/api/news/search",
        params={
            "query": "interest rates",
            "published_after": "2026-10-01",
            "published_before": "2026-10-30",
            "limit": 3,
        },
    )
    assert search.status_code == 200
    assert search.json()["articles"][0]["title"] == "Public company update"
    assert client.post(f"/api/settings/mcp/{server['id']}/test").json()["success"] is True

    disabled = client.put(f"/api/settings/mcp/{server['id']}", json={"enabled": False})
    assert disabled.status_code == 200
    removed = client.delete(f"/api/settings/mcp/{server['id']}")
    assert removed.status_code == 200
    assert removed.json()["servers"] == []


def test_add_failure_is_saved_and_refresh_failure_clears_catalog_without_assignments(
    mcp_settings_client, monkeypatch
):
    client, _, _ = mcp_settings_client

    def fail_discovery(_server):
        raise mcp_remote.MCPRemoteError("Remote response must not be exposed.")

    monkeypatch.setattr(mcp_settings, "discover_tool_metadata", fail_discovery)
    added = client.post(
        "/api/settings/mcp",
        json={
            "name": "Unavailable",
            "url": "https://mcp.example/mcp",
            "token": "private-token",
        },
    )
    assert added.status_code == 200
    server = added.json()["servers"][0]
    assert server["test_status"] == "failed"
    assert server["discovery_status"] == "failed"
    assert server["tools"] == []
    assert "private-token" not in added.text
    assert "Remote response" not in added.text
    assert server["test_error"] == "The MCP endpoint request failed."

    registry = mcp_remote.read_registry()
    registry["servers"][0].update(
        test_status="success",
        test_error=None,
        discovery_status="success",
        tools=mcp_remote.discover_tool_metadata(registry["servers"][0]),
    )
    registry["role_assignments"] = {
        "market_history": [{"server_id": server["id"], "tool": "prices"}],
    }
    mcp_settings._sync_legacy_assignments(registry)
    mcp_settings._save_registry(registry)

    failed_refresh = client.post(f"/api/settings/mcp/{server['id']}/refresh")
    assert failed_refresh.status_code == 200
    refreshed_server = failed_refresh.json()["servers"][0]
    assert refreshed_server["test_status"] == "failed"
    assert refreshed_server["tools"] == []
    assert failed_refresh.json()["role_assignments"] == {
        "market_history": [{"server_id": server["id"], "tool": "prices"}],
    }


def test_endpoint_or_credential_change_invalidates_catalog_but_keeps_explicit_roles(
    mcp_settings_client,
):
    client, _, _ = mcp_settings_client
    server = _add_enabled_server(client)
    assignment = client.put(
        "/api/settings/mcp/assignments",
        json={"role_assignments": {"market_history": [{"server_id": server["id"], "tool": "prices"}]}},
    )
    assert assignment.status_code == 200
    disabled = client.put(f"/api/settings/mcp/{server['id']}", json={"enabled": False})
    assert disabled.status_code == 200

    changed = client.put(
        f"/api/settings/mcp/{server['id']}",
        json={"api_key": "replacement-secret"},
    )
    assert changed.status_code == 200
    changed_server = changed.json()["servers"][0]
    assert changed_server["test_status"] == "not_tested"
    assert changed_server["discovery_status"] == "not_discovered"
    assert changed_server["tools"] == []
    assert changed_server["enabled"] is False
    assert changed.json()["role_assignments"] == {
        "market_history": [{"server_id": server["id"], "tool": "prices"}],
    }

    refreshed = client.post(f"/api/settings/mcp/{server['id']}/refresh")
    assert refreshed.json()["servers"][0]["test_status"] == "success"
    moved = client.put(
        f"/api/settings/mcp/{server['id']}",
        json={"url": "https://mcp.example/other"},
    )
    assert moved.status_code == 200
    moved_server = moved.json()["servers"][0]
    assert moved_server["test_status"] == "not_tested"
    assert moved_server["tools"] == []
    assert moved.json()["role_assignments"] == {
        "market_history": [{"server_id": server["id"], "tool": "prices"}],
    }


def test_enabled_server_is_disabled_if_credential_refresh_fails(mcp_settings_client, monkeypatch):
    client, _, _ = mcp_settings_client
    server = _add_enabled_server(client)

    def fail_discovery(_server):
        raise mcp_remote.MCPRemoteError("remote failure")

    monkeypatch.setattr(mcp_settings, "discover_tool_metadata", fail_discovery)

    changed = client.put(
        f"/api/settings/mcp/{server['id']}",
        json={"api_key": "replacement-secret"},
    )

    assert changed.status_code == 502
    persisted = client.get("/api/settings/mcp").json()["servers"][0]
    assert persisted["enabled"] is False
    assert persisted["test_status"] == "failed"
    assert persisted["discovery_status"] == "failed"
    assert persisted["tools"] == []


def test_server_can_be_enabled_without_role_assignment_after_successful_check(mcp_settings_client):
    client, _engine, _mock = mcp_settings_client
    server = client.post(
        "/api/settings/mcp",
        json={"name": "Unassigned", "url": "https://mcp.example/mcp"},
    ).json()["servers"][0]

    enabled = client.put(f"/api/settings/mcp/{server['id']}", json={"enabled": True})

    assert enabled.status_code == 200
    assert enabled.json()["servers"][0]["enabled"] is True
    assert enabled.json()["role_assignments"] == {}


def test_server_enable_fails_when_live_discovery_check_fails(mcp_settings_client, monkeypatch):
    client, _engine, _mock = mcp_settings_client
    server = client.post(
        "/api/settings/mcp",
        json={"name": "Unavailable", "url": "https://mcp.example/mcp"},
    ).json()["servers"][0]

    def fail_test(_server):
        raise mcp_remote.MCPRemoteError("remote failure")

    monkeypatch.setattr(mcp_settings, "discover_tool_metadata", fail_test)

    enabled = client.put(f"/api/settings/mcp/{server['id']}", json={"enabled": True})

    assert enabled.status_code == 502
    assert enabled.json()["detail"] == "The MCP endpoint request failed."
    assert client.get("/api/settings/mcp").json()["servers"][0]["enabled"] is False


def test_mcp_settings_mutations_preserve_origin_check(mcp_settings_client):
    client, _, _ = mcp_settings_client
    response = client.post(
        "/api/settings/mcp",
        headers={"Origin": "https://attacker.example"},
        json={"name": "bad", "url": "https://mcp.example/mcp"},
    )
    assert response.status_code == 403


def test_ordered_role_assignments_span_servers_and_server_removal_cleans_them(mcp_settings_client):
    client, _engine, _mock = mcp_settings_client
    first = client.post(
        "/api/settings/mcp",
        json={"name": "First", "url": "https://mcp.example/mcp"},
    ).json()["servers"][0]
    second = client.post(
        "/api/settings/mcp",
        json={"name": "Second", "url": "https://mcp.example/mcp"},
    ).json()["servers"][1]

    ordered = {
        "role_assignments": {
            "market_history": [
                {"server_id": first["id"], "tool": "prices"},
                {"server_id": second["id"], "tool": "prices"},
            ],
        },
    }
    saved = client.put("/api/settings/mcp/assignments", json=ordered)
    assert saved.status_code == 200
    assert saved.json()["role_assignments"]["market_history"] == ordered["role_assignments"]["market_history"]
    for server in (first, second):
        enabled = client.put(f"/api/settings/mcp/{server['id']}", json={"enabled": True})
        assert enabled.status_code == 200

    # Moving an alternate to index zero is the explicit operator selection.
    ordered["role_assignments"]["market_history"].reverse()
    selected = client.put("/api/settings/mcp/assignments", json=ordered)
    assert selected.json()["role_assignments"]["market_history"][0]["server_id"] == second["id"]

    removed = client.delete(f"/api/settings/mcp/{second['id']}")
    assert removed.status_code == 200
    assert removed.json()["role_assignments"]["market_history"] == [
        {"server_id": first["id"], "tool": "prices"},
    ]


def test_role_assignments_validate_against_saved_catalog_when_server_is_unavailable(
    mcp_settings_client, monkeypatch
):
    client, _, _ = mcp_settings_client
    server = _add_enabled_server(client)

    async def unavailable(_server):
        raise AssertionError("Assignment validation must not contact the MCP server.")

    monkeypatch.setattr(mcp_remote, "_list_tools", unavailable)
    response = client.put(
        "/api/settings/mcp/assignments",
        json={
            "role_assignments": {
                "market_history": [{"server_id": server["id"], "tool": "prices"}],
            },
        },
    )

    assert response.status_code == 200
    assert response.json()["role_assignments"]["market_history"] == [
        {"server_id": server["id"], "tool": "prices"},
    ]


def test_refresh_preserves_role_assignments_changed_during_remote_discovery(
    mcp_settings_client, monkeypatch
):
    client, _, _ = mcp_settings_client
    server = _add_enabled_server(client)
    concurrent_assignments = {
        "market_history": [{"server_id": server["id"], "tool": "prices"}],
    }

    def update_assignments_during_refresh(current_server):
        registry = mcp_remote.read_registry()
        registry["role_assignments"] = concurrent_assignments
        mcp_settings._sync_legacy_assignments(registry)
        configuration.write_settings({mcp_remote.REGISTRY_SETTING: registry})
        current_server["test_status"] = "success"
        current_server["test_error"] = None
        current_server["discovery_status"] = "success"
        return True, "Connection successful; tools discovered."

    monkeypatch.setattr(mcp_settings, "_record_refresh", update_assignments_during_refresh)

    refreshed = client.post(f"/api/settings/mcp/{server['id']}/refresh")

    assert refreshed.status_code == 200
    assert refreshed.json()["role_assignments"] == concurrent_assignments


def test_role_assignment_accepts_tools_without_role_contract_schemas(mcp_settings_client):
    client, _, _ = mcp_settings_client
    server = _add_enabled_server(client)
    saved = client.put(
        "/api/settings/mcp/assignments",
        json={"role_assignments": {"market_history": [{"server_id": server["id"], "tool": "prices"}]}},
    )
    assert saved.status_code == 200

    non_contract = client.put(
        "/api/settings/mcp/assignments",
        json={"role_assignments": {"general_news": [{"server_id": server["id"], "tool": "symbols"}]}},
    )

    assert non_contract.status_code == 200
    assert non_contract.json()["role_assignments"] == {
        "general_news": [{"server_id": server["id"], "tool": "symbols"}],
    }
    assert mcp_remote.read_registry()["role_assignments"] == non_contract.json()["role_assignments"]


def test_legacy_registry_settings_response_migrates_all_assignments(mcp_settings_client):
    client, _engine, _mock = mcp_settings_client
    legacy = {
        "servers": [{
            "id": "11111111-1111-4111-8111-111111111111",
            "name": "Legacy",
            "url": "https://mcp.example/mcp",
            "token": "",
            "api_key": "",
            "enabled": True,
            "assignments": {"market_history": "prices", "general_news": "headlines"},
        }],
    }
    configuration.write_settings({mcp_remote.REGISTRY_SETTING: legacy})

    response = client.get("/api/settings/mcp")

    assert response.status_code == 200
    assert response.json()["role_assignments"] == {
        "market_history": [{"server_id": legacy["servers"][0]["id"], "tool": "prices"}],
        "general_news": [{"server_id": legacy["servers"][0]["id"], "tool": "headlines"}],
    }
    # Reading old data does not write or discard the original format.
    assert mcp_remote.get_setting(mcp_remote.REGISTRY_SETTING) == legacy


def test_scheduled_collector_role_reads_same_encrypted_registry(mcp_settings_client, monkeypatch):
    from runtime_settings import get_setting

    registry = {"servers": [{"id": "scheduled", "token": "encrypted-provider-token"}]}
    configuration.write_settings({mcp_remote.REGISTRY_SETTING: registry})
    monkeypatch.setenv("TRADING_PROCESS_ROLE", "collector")

    assert get_setting(mcp_remote.REGISTRY_SETTING) == registry


def _add_enabled_server(client, name="Enabled"):
    added = client.post(
        "/api/settings/mcp",
        json={"name": name, "url": "https://mcp.example/mcp"},
    )
    assert added.status_code == 200
    server = added.json()["servers"][-1]
    enabled = client.put(f"/api/settings/mcp/{server['id']}", json={"enabled": True})
    assert enabled.status_code == 200
    return server


class AutoConfigureLLMMock:
    def __init__(self, content=None, error=None):
        self.content = content
        self.error = error
        self.prompts = []

    async def ainvoke(self, prompt):
        self.prompts.append(prompt)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(content=self.content)


def _assignment_response(assignments):
    return json.dumps({"assignments": assignments})


def test_auto_configure_persists_semantic_llm_selections_and_reports_unmatched_roles(
    mcp_settings_client, monkeypatch
):
    client, _, _ = mcp_settings_client
    server = _add_enabled_server(client)
    llm = AutoConfigureLLMMock(_assignment_response({
        "market_history": {"server_id": server["id"], "tool": "prices"},
        "general_news": {"server_id": server["id"], "tool": "headlines"},
    }))
    monkeypatch.setattr(mcp_settings, "get_llm", lambda: llm)

    response = client.post("/api/settings/mcp/auto-configure")

    assert response.status_code == 200
    body = response.json()
    assert body["role_assignments"] == {
        "market_history": [{"server_id": server["id"], "tool": "prices"}],
        "general_news": [{"server_id": server["id"], "tool": "headlines"}],
    }
    assert body["unmatched_roles"] == ["market_search", "stock_news", "industry_news"]
    assert body["servers"][0]["assignments"] == {
        "market_history": "prices",
        "general_news": "headlines",
    }
    assert "input_schema" not in llm.prompts[0]
    assert "not role-compatibility contracts" in llm.prompts[0]
    assert mcp_remote.read_registry()["role_assignments"] == body["role_assignments"]


def test_auto_configure_uses_metadata_without_role_schema_filtering(
    mcp_settings_client, monkeypatch
):
    client, _, _ = mcp_settings_client
    server = _add_enabled_server(client)
    discovered = mcp_settings.discover_tool_metadata(server)
    large_incompatible_schema = {
        "type": "object",
        "properties": {},
        "required": [],
        "description": "x" * 14_000,
    }
    discovered.extend(
        {
            "name": f"unrelated_{index}",
            "description": "Unrelated tool",
            "input_schema": large_incompatible_schema,
            "output_schema": large_incompatible_schema,
        }
        for index in range(5)
    )
    serialized_raw_metadata = json.dumps(discovered, separators=(",", ":"))
    assert len(serialized_raw_metadata.encode("utf-8")) > mcp_settings.MAX_AUTO_CONFIGURE_METADATA_BYTES

    registry = mcp_remote.read_registry()
    registry["servers"][0]["tools"] = discovered
    mcp_settings._save_registry(registry)

    def no_remote_discovery(_server):
        raise AssertionError("auto-configure must use the stored catalog")

    monkeypatch.setattr(mcp_settings, "discover_tool_metadata", no_remote_discovery)
    llm = AutoConfigureLLMMock(_assignment_response({
        "market_history": {"server_id": server["id"], "tool": "prices"},
    }))
    monkeypatch.setattr(mcp_settings, "get_llm", lambda: llm)

    response = client.post("/api/settings/mcp/auto-configure")

    assert response.status_code == 200
    assert response.json()["role_assignments"] == {
        "market_history": [{"server_id": server["id"], "tool": "prices"}],
    }
    assert "unrelated_0" in llm.prompts[0]
    assert "input_schema" not in llm.prompts[0]
    assert len(llm.prompts[0].encode("utf-8")) < mcp_settings.MAX_AUTO_CONFIGURE_METADATA_BYTES


def test_auto_configure_skips_invented_tool_choices_and_replaces_old_assignments(
    mcp_settings_client, monkeypatch
):
    client, _, _ = mcp_settings_client
    server = _add_enabled_server(client)
    old_assignments = client.put(
        "/api/settings/mcp/assignments",
        json={"role_assignments": {"market_history": [{"server_id": server["id"], "tool": "prices"}]}},
    )
    assert old_assignments.status_code == 200
    llm = AutoConfigureLLMMock(_assignment_response({
        "market_history": {
            "server_id": server["id"],
            "tool": "prices",
        },
        "general_news": {"server_id": server["id"], "tool": "symbols"},
        "market_search": {"server_id": server["id"], "tool": "not-discovered"},
    }))
    monkeypatch.setattr(mcp_settings, "get_llm", lambda: llm)

    response = client.post("/api/settings/mcp/auto-configure")

    assert response.status_code == 200
    assert response.json()["role_assignments"] == {
        "market_history": [{"server_id": server["id"], "tool": "prices"}],
        "general_news": [{"server_id": server["id"], "tool": "symbols"}],
    }
    assert response.json()["unmatched_roles"] == [
        "market_search", "stock_news", "industry_news"
    ]
    assert mcp_remote.read_registry()["role_assignments"] == response.json()["role_assignments"]


def test_auto_configure_excludes_disabled_servers_from_discovery_and_allowlist(
    mcp_settings_client, monkeypatch
):
    client, _, _ = mcp_settings_client
    _add_enabled_server(client, "Enabled")
    disabled_response = client.post(
        "/api/settings/mcp",
        json={"name": "Disabled", "url": "https://mcp.example/mcp"},
    )
    disabled = disabled_response.json()["servers"][-1]
    discovered_ids = []
    def track_discovery(server):
        discovered_ids.append(server["id"])
        raise AssertionError("auto-configure must not rediscover tools")

    llm = AutoConfigureLLMMock(_assignment_response({
        "market_history": {"server_id": disabled["id"], "tool": "prices"},
    }))
    monkeypatch.setattr(mcp_settings, "discover_tool_metadata", track_discovery)
    monkeypatch.setattr(mcp_settings, "get_llm", lambda: llm)

    response = client.post("/api/settings/mcp/auto-configure")

    assert response.status_code == 200
    assert discovered_ids == []
    assert disabled["id"] not in llm.prompts[0]
    assert response.json()["role_assignments"] == {}
    assert "market_history" in response.json()["unmatched_roles"]


def test_auto_configure_without_enabled_servers_or_discovered_tools_skips_llm(
    mcp_settings_client, monkeypatch
):
    client, _, _ = mcp_settings_client
    client.post(
        "/api/settings/mcp",
        json={"name": "Disabled", "url": "https://mcp.example/mcp"},
    )
    llm = AutoConfigureLLMMock()
    monkeypatch.setattr(mcp_settings, "get_llm", lambda: llm)

    no_enabled = client.post("/api/settings/mcp/auto-configure")

    assert no_enabled.status_code == 200
    assert no_enabled.json()["unmatched_roles"] == [
        "market_history", "market_search", "stock_news", "industry_news", "general_news"
    ]
    assert llm.prompts == []

    enabled = _add_enabled_server(client)
    registry = mcp_remote.read_registry()
    next(server for server in registry["servers"] if server["id"] == enabled["id"])["tools"] = []
    mcp_settings._save_registry(registry)
    no_tools = client.post("/api/settings/mcp/auto-configure")

    assert no_tools.status_code == 200
    assert no_tools.json()["role_assignments"] == {}
    assert no_tools.json()["unmatched_roles"] == [
        "market_history", "market_search", "stock_news", "industry_news", "general_news"
    ]
    assert llm.prompts == []


@pytest.mark.parametrize(
    ("error", "status_code"),
    [(RuntimeError("provider unavailable"), 503), (httpx.ConnectError("provider unavailable"), 502)],
)
def test_auto_configure_llm_failure_does_not_replace_saved_assignments(
    mcp_settings_client, monkeypatch, error, status_code
):
    client, _, _ = mcp_settings_client
    server = _add_enabled_server(client)
    saved = client.put(
        "/api/settings/mcp/assignments",
        json={"role_assignments": {"market_history": [{"server_id": server["id"], "tool": "prices"}]}},
    )
    assert saved.status_code == 200
    monkeypatch.setattr(mcp_settings, "get_llm", lambda: AutoConfigureLLMMock(error=error))

    response = client.post("/api/settings/mcp/auto-configure")

    assert response.status_code == status_code
    assert mcp_remote.read_registry()["role_assignments"] == saved.json()["role_assignments"]


def test_auto_configure_does_not_overwrite_concurrent_role_assignment_changes(
    mcp_settings_client, monkeypatch
):
    client, _, _ = mcp_settings_client
    server = _add_enabled_server(client)

    class ConcurrentUpdateLLMMock(AutoConfigureLLMMock):
        async def ainvoke(self, prompt):
            self.prompts.append(prompt)
            concurrent_registry = mcp_remote.read_registry()
            concurrent_registry["role_assignments"] = {
                "general_news": [{"server_id": server["id"], "tool": "headlines"}],
            }
            mcp_settings._sync_legacy_assignments(concurrent_registry)
            configuration.write_settings({mcp_remote.REGISTRY_SETTING: concurrent_registry})
            return SimpleNamespace(content=_assignment_response({
                "market_history": {"server_id": server["id"], "tool": "prices"},
            }))

    monkeypatch.setattr(mcp_settings, "get_llm", lambda: ConcurrentUpdateLLMMock())

    response = client.post("/api/settings/mcp/auto-configure")

    assert response.status_code == 409
    assert mcp_remote.read_registry()["role_assignments"] == {
        "general_news": [{"server_id": server["id"], "tool": "headlines"}],
    }


def test_auto_configure_rejects_cross_origin_invocation(mcp_settings_client):
    client, _, _ = mcp_settings_client

    response = client.post(
        "/api/settings/mcp/auto-configure",
        headers={"Origin": "https://attacker.example"},
    )

    assert response.status_code == 403


EODHD_SEARCH_ROWS = [
    {"Code": "AIRBUS80", "Exchange": "BK", "Name": "Airbus SE", "Type": "Common Stock", "Country": "Thailand", "Currency": "THB", "ISIN": None, "isPrimary": False},
    {"Code": "AIR", "Exchange": "XETRA", "Name": "Airbus SE", "Type": "Common Stock", "Country": "Germany", "Currency": "EUR", "ISIN": "NL0000235190", "isPrimary": False},
    {"Code": "AIR", "Exchange": "PA", "Name": "Airbus Group SE", "Type": "Common Stock", "Country": "France", "Currency": "EUR", "ISIN": "NL0000235190", "isPrimary": True},
    {"Code": "AIR", "Exchange": "PA", "Name": "Duplicate listing", "Type": "Common Stock", "Country": "France", "Currency": "EUR", "isPrimary": False},
    {"Code": "bad symbol!", "Exchange": "US", "Name": "Rejected", "Currency": "USD"},
    {"Code": "EADSY", "Exchange": "US", "Name": "x" * 500, "Type": "Common Stock", "Country": "USA", "Currency": "USD"},
]


def test_direct_search_maps_eodhd_rows_without_the_llm():
    # EODHD returns the rows as a JSON string inside structured content.
    wrapped = {"result": json.dumps(EODHD_SEARCH_ROWS)}
    rows = mcp_remote._result_rows(wrapped)

    matches = mcp_remote._direct_search_matches(rows, limit=10)

    assert [match["symbol"] for match in matches] == ["AIR.PA", "AIRBUS80.BK", "AIR.XETRA", "EADSY.US"]
    assert matches[0] == {
        "symbol": "AIR.PA", "name": "Airbus Group SE", "type": "Common Stock",
        "region": "France", "exchange": "PA", "currency": "EUR",
    }
    assert len(matches[3]["name"]) == 200  # truncated, not rejected
    assert len(mcp_remote._direct_search_matches(rows, limit=2)) == 2


def test_direct_search_arguments_follow_the_tool_schema():
    schema = {"properties": {"query": {}, "limit": {}, "exchange": {}}, "required": ["query"]}
    assert mcp_remote._direct_search_arguments(schema, "airbus", 10) == {"query": "airbus", "limit": 10}
    assert mcp_remote._direct_search_arguments({"properties": {"q": {}}}, "air", 5) == {"q": "air"}
    # Required inputs we cannot supply, or no query parameter: use the LLM path instead.
    assert mcp_remote._direct_search_arguments({"properties": {"query": {}, "market": {}}, "required": ["query", "market"]}, "a", 5) is None
    assert mcp_remote._direct_search_arguments({"properties": {"ticker": {}}}, "a", 5) is None


def test_result_rows_finds_nested_lists_and_rejects_unusable_results():
    assert mcp_remote._result_rows({"matches": [{"symbol": "ACME"}]}) == [{"symbol": "ACME"}]
    assert mcp_remote._result_rows({"content": ['{"data": [{"Code": "X"}]}']}) == [{"Code": "X"}]
    assert mcp_remote._result_rows({"result": "[]"}) == []
    assert mcp_remote._result_rows({"content": ["no data available"]}) is None


def test_symbol_search_falls_back_to_the_llm_when_direct_search_does_not_fit(protocol_mock, monkeypatch):
    llm = DeterministicRoleLLM()
    monkeypatch.setattr(mcp_remote, "get_llm", lambda: llm)
    monkeypatch.setattr(mcp_remote, "_direct_search_arguments", lambda *_args: None)

    matches = mcp_remote.MCPMarketDataProvider().search_symbols("Acme", limit=3)

    assert matches[0]["symbol"] == "ACME"
    assert llm.bound_names == [["assigned_tool_0"]]


def test_symbol_search_direct_path_skips_the_llm(protocol_mock, monkeypatch):
    monkeypatch.setattr(mcp_remote, "get_llm", lambda: pytest.fail("direct search must not use the LLM"))

    matches = mcp_remote.MCPMarketDataProvider().search_symbols("Acme", limit=3)

    assert matches[0]["symbol"] == "ACME"
    assert ("symbols", {"query": "Acme", "limit": 3}) in protocol_mock.calls


def test_direct_history_maps_eodhd_rows():
    rows = mcp_remote._result_rows({"result": json.dumps([
        {"date": "2026-11-26", "open": 170.1, "high": 173, "low": 169.5, "close": 172.4, "adjusted_close": 172.4, "volume": 1200000},
        {"date": "2026-11-27", "open": 172.4, "high": 175, "low": 171, "close": 174.2, "adjusted_close": 174.2, "volume": 980000.0},
    ])})
    history = mcp_remote._direct_history(rows)
    assert history["2026-11-27"] == {"open": 172.4, "high": 175.0, "low": 171.0, "close": 174.2, "volume": 980000, "date": "2026-11-27"}
    assert list(history) == ["2026-11-26", "2026-11-27"]


@pytest.mark.parametrize("bad_row", [
    {"date": "2026-11-27", "open": 1, "high": 1, "low": 1, "close": -1, "volume": 1},
    {"date": "not a date", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1},
    {"date": "2026-11-27", "open": 1, "high": 1, "low": 1, "close": "1", "volume": 1},
    {"date": "2026-11-27", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1.5},
    {"date": "2026-11-27", "open": 1, "high": 1, "low": 1, "close": float("nan"), "volume": 1},
    {"symbol": "ACME"},
])
def test_direct_history_rejects_rows_that_are_not_clean_prices(bad_row):
    assert mcp_remote._direct_history([bad_row]) is None


def test_direct_history_keeps_the_most_recent_rows(monkeypatch):
    monkeypatch.setattr(mcp_remote, "MAX_HISTORY_ROWS", 2)
    rows = [{"date": f"2026-11-2{day}", "open": 1, "high": 1, "low": 1, "close": day, "volume": 1} for day in range(5)]
    assert list(mcp_remote._direct_history(rows)) == ["2026-11-23", "2026-11-24"]


def test_direct_history_arguments_follow_the_tool_schema():
    assert mcp_remote._direct_history_arguments({"properties": {"ticker": {}, "start_date": {}}, "required": ["ticker"]}, "AIR.PA") == {"ticker": "AIR.PA"}
    assert mcp_remote._direct_history_arguments({"properties": {"symbol": {}}}, "AIR.PA") == {"symbol": "AIR.PA"}
    assert mcp_remote._direct_history_arguments({"properties": {"ticker": {}, "interval": {}}, "required": ["ticker", "interval"]}, "X") is None


def test_history_direct_path_skips_the_llm(protocol_mock, monkeypatch):
    monkeypatch.setattr(mcp_remote, "get_llm", lambda: pytest.fail("direct history must not use the LLM"))
    history = mcp_remote.MCPMarketDataProvider().get_historical_stock_data("ACME")
    assert history and all(set(row) == {"open", "high", "low", "close", "volume", "date"} for row in history.values())


@pytest.mark.parametrize("answer", [
    '{"articles":[]}',
    '```json\n{"articles":[]}\n```',
    '  ```JSON\n{"articles":[]}\n```  ',
    '```\n{"articles":[]}\n```',
])
def test_llm_json_accepts_bare_or_fenced_json(answer):
    assert mcp_remote._llm_json(answer) == {"articles": []}


@pytest.mark.parametrize("answer", [
    'Here you go: {"articles":[]}',
    '```json\n{"articles":[]}\n``` and more text',
    '```json\n{"articles":[]}',
])
def test_llm_json_still_rejects_prose_or_broken_fences(answer):
    with pytest.raises(ValueError):
        mcp_remote._llm_json(answer)


def test_fenced_model_answer_is_accepted_end_to_end(protocol_mock, monkeypatch):
    class FencedLLM(DeterministicRoleLLM):
        async def ainvoke(self, messages):
            response = await super().ainvoke(messages)
            if isinstance(getattr(response, "content", None), str):
                return SimpleNamespace(content=f"```json\n{response.content}\n```")
            return response

    monkeypatch.setattr(mcp_remote, "get_llm", FencedLLM)
    result = mcp_remote.get_news("stock_news", "ACME", "2026-10-01", "2026-10-30", 5)
    assert result["articles"][0]["title"] == "Public company update"
