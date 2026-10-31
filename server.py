import asyncio
import json
import os
from aiohttp import web

request_log = []


def launching_info():
    return {
        "launching": {
            "status": {"code": 200, "message": "IN_SERVICE"},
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
                # Gamebase validates the selected provider against this map
                # before it sends idPLogin. Guest requires an entry even
                # though it doesn't use OAuth client credentials.
                "idP": {
                    "guest": {
                        "clientId": "",
                        "clientSecret": "",
                        "additional": "",
                    }
                },
            },
            "maintenance": None,
            "notice": None,
        },
        "tcProduct": {
            "gamebase": {"appKey": "render-local-gamebase"},
            "tcLaunching": {"appKey": "render-local-launching"},
            "iap": {"appKey": "render-local-iap"},
            "push": {"appKey": "render-local-push"},
        },
        # Gamebase's IAP adapter refuses to initialize unless the selected
        # store code is present in LaunchingInfo.tcIap. This local mapping is
        # only a bootstrap placeholder; it does not enable real purchases.
        "tcIap": [{"id": "render-local-iap-google", "storeCode": "GG"}],
        "tcLaunching": "",
    }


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
        **launching_info(),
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
        # Retain enough traffic to include authentication requests even when
        # the SDK continues polling getLaunching in the background.
        del request_log[:-1000]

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
                **launching_info(),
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
            }
        elif api_id == "getLaunchingStatus":
            reply = {
                "header": header,
                "status": {
                    "code": 200,
                    "message": "IN_SERVICE",
                },
            }
        elif api_id in ("idPLogin", "tokenLogin"):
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
        elif api_id == "getGamebaseProducts":
            # This local environment has no real IAP catalog. Return a
            # successful empty catalog so the optional product-list request
            # doesn't turn into Gamebase's generic 8999 error. This does not
            # enable or simulate purchases.
            reply = {
                "header": header,
                "productList": [],
                "products": [],
                "invalidProducts": [],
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
