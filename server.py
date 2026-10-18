import asyncio
import json
import os
from datetime import datetime
from http import HTTPStatus

from websockets.asyncio.server import serve
from websockets.http11 import Request, Response


def log(message):
    print(f"{datetime.now().isoformat(timespec='seconds')} {message}", flush=True)


def http_health(connection, request):
    if request.path == "/healthz":
        body = b"ok"
        return Response(
            HTTPStatus.OK,
            "OK",
            [("Content-Type", "text/plain"), ("Content-Length", str(len(body)))],
            body,
        )
    return None


async def handler(ws):
    log("client connected")

    async for raw in ws:
        log(f"request: {raw}")

        try:
            request = json.loads(raw)
            api_id = request.get("apiId")
            headers = request.get("headers", {})
            transaction_id = headers.get(
                "X-TCGB-Transaction-Id",
                "render-local-test",
            )
        except Exception:
            api_id = None
            transaction_id = "render-local-test"

        header = {
            "resultCode": 0,
            "resultMessage": "SUCCESS",
            "transactionId": transaction_id,
            "isSuccessful": True,
        }

        if api_id == "getLaunching":
            reply = {
                "header": header,
                "status": {
                    "code": 200,
                    "message": "IN_SERVICE",
                },
                "app": {
                    "typeCode": "REAL",
                    "language": {
                        "deviceLanguage": "ja",
                    },
                    "termsService": {
                        "showTermsFlag": False,
                        "termsUrl": "",
                    },
                    "loginUrls": {
                        "gamebaseUrl": https://gamebase-mock.onrender.com"",
                    },
                    "install": {
                        "url": "",
                    },
                    "customerService": {
                        "accessInfo": "",
                        "type": "",
                        "url": "",
                    },
                    "relatedUrls": {},
                    "idP": {},
                },
                "maintenance": None,
                "notice": None,
                "tcProduct": {
                    "gamebase": {
                        "appKey": "render-local-gamebase",
                    },
                    "tcLaunching": {
                        "appKey": "render-local-launching",
                    },
                },
            }

        elif api_id == "getLaunchingStatus":
            reply = {
                "header": header,
                "status": {
                    "code": 200,
                    "message": "IN_SERVICE",
                },
            }

        elif api_id == "idPLogin":
            reply = {
                "header": header,
                "member": {
                    "appId": "render-local",
                    "userId": "local-guest-user",
                    "valid": "Y",
                    "authList": [
                        {
                            "idPCode": "guest",
                            "userId": "local-guest-user",
                        }
                    ],
                },
                "token": {
                    "accessToken": "local-guest-access-token",
                    "accessTokenSecret": "",
                },
            }

        else:
            reply = {
                "header": {
                    "resultCode": -1,
                    "resultMessage": "UNIMPLEMENTED_LOCAL_API",
                    "transactionId": transaction_id,
                    "isSuccessful": False,
                }
            }

        response = json.dumps(reply, separators=(",", ":"))
        await ws.send(response)
        log(f"response: {response}")


async def main():
    port = int(os.environ.get("PORT", "10000"))

    async with serve(
        handler,
        "0.0.0.0",
        port,
        process_request=http_health,
    ):
        log(f"listening on port {port}")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
