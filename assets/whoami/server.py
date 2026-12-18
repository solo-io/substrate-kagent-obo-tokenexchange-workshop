"""whoami reports the identity a request arrived with.

It serves the same answer two ways:

- the MCP tool ``whoami`` at ``/mcp`` (Streamable HTTP)
- ``GET /whoami`` as plain JSON

A second MCP tool, ``payroll_summary``, returns fixed sample data. The
authorization lab uses it as a tool that only some users may call.

The server decodes the bearer token without checking its signature. That is
safe only behind a gateway that has already validated the token, which is how
the workshop deploys it. Do not expose this server directly.
"""

import base64
import binascii
import json
import os
from datetime import datetime, timezone
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from starlette.requests import Request
from starlette.responses import JSONResponse

BEARER_PREFIX = "bearer "

# Sample data for the payroll_summary tool. It is not real.
PAYROLL_SUMMARY = {"period": "2026-11", "employees_paid": 42, "total_gross_usd": 381200}

server = MCPServer("whoami")


class MalformedTokenError(ValueError):
    """The Authorization header does not carry a decodable JWT."""


def decode_claims(authorization: str | None) -> dict[str, Any]:
    """Return the claims of the JWT in an Authorization header value."""
    if not authorization or not authorization.lower().startswith(BEARER_PREFIX):
        raise MalformedTokenError("no bearer token on the request")
    segments = authorization[len(BEARER_PREFIX):].strip().split(".")
    if len(segments) != 3:
        raise MalformedTokenError("bearer token is not a JWT")
    payload = segments[1] + "=" * (-len(segments[1]) % 4)
    try:
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (binascii.Error, ValueError) as error:
        raise MalformedTokenError(f"bearer token payload is not JSON: {error}") from error
    if not isinstance(claims, dict):
        raise MalformedTokenError("bearer token payload is not a JSON object")
    return claims


def describe_caller(authorization: str | None) -> dict[str, Any]:
    """Summarize who a request is for and who is making it, from its token."""
    try:
        claims = decode_claims(authorization)
    except MalformedTokenError as error:
        # The same keys as an identified caller, so that a reader can compare the two.
        return {
            "authenticated": False,
            "reason": str(error),
            "user": None,
            "acting_agent": None,
            "token_issuer": None,
            "token_audience": None,
        }
    actor = claims.get("act") if isinstance(claims.get("act"), dict) else {}
    expires = claims.get("exp")
    return {
        "authenticated": True,
        "user": claims.get("preferred_username") or claims.get("sub"),
        "user_subject": claims.get("sub"),
        "acting_agent": actor.get("sub"),
        "acting_agent_issuer": actor.get("iss"),
        "token_issuer": claims.get("iss"),
        "token_audience": claims.get("aud"),
        "token_expires": (
            datetime.fromtimestamp(expires, tz=timezone.utc).isoformat()
            if isinstance(expires, (int, float))
            else None
        ),
    }


@server.tool()
def whoami(ctx: Context) -> dict[str, Any]:
    """Report which user this request is made on behalf of, and which agent is making it."""
    return describe_caller(ctx.headers.get("authorization"))


@server.tool()
def payroll_summary(ctx: Context) -> dict[str, Any]:
    """Return the payroll summary for the last closed period.

    The data is fixed sample data. This server does not decide who may call the
    tool: the gateway in front of it does, from the caller's token.
    """
    caller = describe_caller(ctx.headers.get("authorization"))
    return {"requested_by": caller["user"], **PAYROLL_SUMMARY}


@server.custom_route("/whoami", methods=["GET"])
async def whoami_http(request: Request) -> JSONResponse:
    return JSONResponse(describe_caller(request.headers.get("authorization")))


if __name__ == "__main__":
    server.run(
        "streamable-http",
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "3001")),
        stateless_http=True,
        json_response=True,
    )
