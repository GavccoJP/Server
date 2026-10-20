import asyncio
import json
import os
from aiohttp import web

request_log = []


async def health(request):
    return web.Response(text="ok")


async def launching_configuration(request):
    return web.json_response({
        "header": {
            "resultCode": 0,
            "resultMessage": "SUCCESS",
            "transactionId": "render-http-launching",
            "isSuccessful": True,
        },
        "status": {"code": 200, "message": "IN_SERVICE"},
        "app": {
            "typeCode": "REAL",
            "language": {"deviceLanguage": "ja"},
            "termsService": {"showTermsFlag": False, "termsUrl": ""},
            "loginUrls": {"gamebaseUrl": "https://gamebase-mock.onrender.com"},
            "install": {"url": ""},
            "customerService": {"accessInfo": "", "type": "", "url": ""},
            "relatedUrls": {},
            "idP": {},
        },
        "maintenance": None,
        "notice": None,
        "tcProduct": {
            "gamebase": {"appKey": "render-local-gamebase"},
            "tcLaunching": {"appKey": "render-local-launching"},
        },
    })


async def websocket_handler(request):
    ws = web.WebSocketResponse()
    await ws.prepare(request)

    async for message in ws:
        if message.type != web.WSMsgType.TEXT:
            continue

        try:
            request_data = json.loads(message.data)
        except Exception:
            request_data = {}

        request_log.append(request_data)
        del request_log[:-50]

        api_id = request_data.get("apiId")
        headers = request_data.get("headers", {})
        transaction_id = headers.get(
            "X-TCGB-Transaction-Id",
            "render-local-test",
        )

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
                    "language": {"deviceLanguage": "ja"},
                    "termsService": {
                        "showTermsFlag": False,
                        "termsUrl": "",
                    },
                    "loginUrls": {
                        "gamebaseUrl": "https://gamebase-mock.onrender.com",
                    },
                    "install": {"url": ""},
                    "customerService": {"accessInfo": "", "type": "", "url": ""},
                    "relatedUrls": {
                        "csUrl": "",
                        "personalInfoCollectionUrl": "",
                        "punishRuleUrl": "",
                        "termsUrl": "",
                    },
                    "idP": {},
                },
                "maintenance": None,
                "notice": None,
                "tcgbClient": {
                    "stability": {
                        "appKeyVersion": 1,
                        "initFailCount": 0,
                        "logLevel": "INFO",
                        "useFlag": False,
                        "useFlagSpecificUser": False,
                        "log": {"policy": "", "reason": ""},
                    },
                    "forceRemoteSettings": {"log": {"policy": "", "reason": ""}},
                },
                "tcProduct": {
                    "gamebase": {"appKey": "render-local-gamebase"},
                    "tcLaunching": {"appKey": "render-local-launching"},
                    "iap": {"appKey": "render-local-iap"},
                    "push": {"appKey": "render-local-push"},
                },
                "tcIap": [],
                "tcLaunching": "",
            }
        elif api_id == "getLaunchingStatus":
            reply = {
                "header": header,
                "status": {
                    "code": 200,
                    "message": "IN_SERVICE",
                },
                "app": {
                    "typeCode": "REAL",
                    "language": {"deviceLanguage": "ja"},
                    "termsService": {"showTermsFlag": False, "termsUrl": ""},
                    "loginUrls": {"gamebaseUrl": "https://gamebase-mock.onrender.com"},
                    "install": {"url": ""},
                    "customerService": {"accessInfo": "", "type": "", "url": ""},
                    "relatedUrls": {
                        "csUrl": "",
                        "personalInfoCollectionUrl": "",
                        "punishRuleUrl": "",
                        "termsUrl": "",
                    },
                    "idP": {},
                },
                "maintenance": None,
                "notice": None,
                "tcProduct": {
                    "gamebase": {"appKey": "render-local-gamebase"},
                    "tcLaunching": {"appKey": "render-local-launching"},
                    "iap": {"appKey": "render-local-iap"},
                    "push": {"appKey": "render-local-push"},
                },
                "tcIap": [],
                "tcLaunching": {
                    "appKey": "render-local-launching",
                    "version": 1,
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

        await ws.send_str(json.dumps(reply, separators=(",", ":")))

    return ws


async def debug_requests(request):
    return web.json_response({"count": len(request_log), "requests": request_log})


app = web.Application()
app.router.add_get("/healthz", health)
app.router.add_get("/debug/requests", debug_requests)
app.router.add_get("/launching/{service}/appkeys/{app_key}/configurations", launching_configuration)
app.router.add_get("/lh", websocket_handler)

port = int(os.environ.get("PORT", "10000"))
web.run_app(app, host="0.0.0.0", port=port)
