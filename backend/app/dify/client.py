"""Dify 服务 API 的异步客户端。"""

import json
from collections.abc import AsyncIterator
from urllib.parse import urlsplit

import httpx

# 普通请求按秒计；流式回答与文件下载只放宽读超时
REQUEST_TIMEOUT = httpx.Timeout(15.0)
STREAM_TIMEOUT = httpx.Timeout(15.0, read=300.0)
FILE_TIMEOUT = httpx.Timeout(15.0, read=60.0)


class DifyError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(f"{status} {message}")
        self.status = status
        self.message = message


def _unreachable(e: httpx.HTTPError) -> DifyError:
    return DifyError(502, f"无法连接 Dify：{type(e).__name__}")


def _error_from(resp: httpx.Response) -> DifyError:
    message = ""
    try:
        body = resp.json()
        if isinstance(body, dict):
            message = str(body.get("message") or "")
    except ValueError:
        pass
    return DifyError(resp.status_code, message or resp.text[:200])


class DifyClient:
    def __init__(self, base_url: str, api_key: str, user: str, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.user = user
        parts = urlsplit(self.base_url)
        self.origin = f"{parts.scheme}://{parts.netloc}" if parts.netloc else ""
        # Authorization 只按请求附带，避免泄漏到绝对地址的文件下载
        self._client = httpx.AsyncClient(base_url=self.base_url, transport=transport, timeout=REQUEST_TIMEOUT)

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    @property
    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    async def _json(self, method: str, path: str, *, params: dict | None = None, body: dict | None = None) -> dict:
        try:
            resp = await self._client.request(method, path, params=params, json=body, headers=self._auth)
        except httpx.HTTPError as e:
            raise _unreachable(e) from e
        if not resp.is_success:
            raise _error_from(resp)
        return resp.json() if resp.content else {}

    async def parameters(self) -> dict:
        return await self._json("GET", "/parameters", params={"user": self.user})

    async def conversations(self, last_id: str | None = None, limit: int = 20) -> dict:
        params: dict = {"user": self.user, "limit": limit}
        if last_id:
            params["last_id"] = last_id
        return await self._json("GET", "/conversations", params=params)

    async def messages(self, conversation_id: str, first_id: str | None = None, limit: int = 100) -> dict:
        params: dict = {"user": self.user, "conversation_id": conversation_id, "limit": limit}
        if first_id:
            params["first_id"] = first_id
        return await self._json("GET", "/messages", params=params)

    async def stream_chat(self, query: str, conversation_id: str | None) -> AsyncIterator[dict]:
        body = {
            "inputs": {},
            "query": query,
            "response_mode": "streaming",
            "user": self.user,
            "conversation_id": conversation_id or "",
        }
        try:
            async with self._client.stream(
                "POST", "/chat-messages", json=body, headers=self._auth, timeout=STREAM_TIMEOUT
            ) as resp:
                if not resp.is_success:
                    await resp.aread()
                    raise _error_from(resp)
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        event = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    if isinstance(event, dict) and event.get("event") != "ping":
                        yield event
        except httpx.HTTPError as e:
            raise _unreachable(e) from e

    async def delete_conversation(self, conversation_id: str) -> None:
        await self._json("DELETE", f"/conversations/{conversation_id}", body={"user": self.user})

    async def stop(self, task_id: str) -> None:
        await self._json("POST", f"/chat-messages/{task_id}/stop", body={"user": self.user})

    async def feedback(self, message_id: str, rating: str | None, content: str | None) -> None:
        await self._json(
            "POST", f"/messages/{message_id}/feedbacks", body={"rating": rating, "user": self.user, "content": content}
        )

    async def open_file(self, url: str) -> httpx.Response:
        """以流式打开文件（签名链接自带凭证，不带 Authorization）；调用方负责 aclose()。"""
        try:
            resp = await self._client.send(self._client.build_request("GET", url, timeout=FILE_TIMEOUT), stream=True)
        except httpx.HTTPError as e:
            raise _unreachable(e) from e
        if not resp.is_success:
            try:
                await resp.aread()
            except httpx.HTTPError:
                pass
            finally:
                await resp.aclose()
            raise _error_from(resp)
        return resp

    async def aclose(self) -> None:
        await self._client.aclose()
