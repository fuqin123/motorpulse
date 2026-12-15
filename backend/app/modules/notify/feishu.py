"""飞书客户端封装：真实 SDK（配置凭据时）与 mock 模式。

长连接（WebSocket）与卡片回调依赖真实企业自建应用凭据；未配置时全部走 mock：
只落 notifications 表 + 结构化日志，便于无凭据环境联调。
"""
import json
from datetime import UTC, datetime

from app.core.config import get_settings
from app.core.log import get_logger

log = get_logger("feishu")

_feishu_ws = {"connected": False}


def feishu_enabled() -> bool:
    cfg = get_settings()
    return bool(cfg.feishu_app_id and cfg.feishu_app_secret)


def ws_connected() -> bool:
    return _feishu_ws["connected"] and feishu_enabled()


def set_ws_connected(v: bool) -> None:
    _feishu_ws["connected"] = v


def build_alarm_card(alarm: dict, base_url: str) -> dict:
    """告警卡片（交互卡片结构，按钮走跳转链接；真实回调需配置凭据）。"""
    level_names = {"crit": "严重", "warn": "预警", "info": "提示"}
    return {
        "config": {"wide_screen_mode": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"[{level_names.get(alarm['level'], alarm['level'])}] {alarm['title']} · {alarm.get('motorCode') or alarm.get('gatewayCode') or ''}"},
            "template": "red" if alarm["level"] == "crit" else "orange",
        },
        "elements": [
            {"tag": "div", "fields": [
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**编号**\n{alarm['code']}"}},
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**负责人**\n{alarm.get('ownerName') or '未指定'}"}},
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**实测值**\n{alarm.get('valueText') or '-'}"}},
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**阈值**\n{alarm.get('limitText') or '-'}"}},
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**触发时间**\n{alarm['triggeredAt']}"}},
                {"is_short": True, "text": {"tag": "lark_md", "content": f"**连续确认**\n{alarm.get('breachCount', 1)} 次"}},
            ]},
            {"tag": "div", "text": {"tag": "lark_md", "content": f"**处置建议** {alarm.get('advice', '')}"}},
            {"tag": "hr"},
            {"tag": "action", "actions": [
                {"tag": "button", "text": {"tag": "plain_text", "content": "查看详情"}, "type": "primary",
                 "url": f"{base_url}/alarms/{alarm['id']}"},
            ]},
        ],
    }


async def send_card(target_type: str, target_id: str, card: dict) -> tuple[bool, str, str]:
    """发送卡片。返回 (ok, message_id, error)。mock 模式直接成功。"""
    if not feishu_enabled():
        log.info("feishu mock send", target_type=target_type, target_id=target_id, card=json.dumps(card, ensure_ascii=False)[:500])
        return True, f"mock-{datetime.now(UTC).timestamp():.0f}", ""
    try:
        import lark_oapi as lark
        from lark_oapi.api.im.v2 import CreateMessageRequest, CreateMessageRequestBody

        client = lark.Client.builder().app_id(get_settings().feishu_app_id).app_secret(get_settings().feishu_app_secret).build()
        receive_id_type = "chat_id" if target_type == "chat" else "open_id"
        req = CreateMessageRequest()
        req.receive_id_type = receive_id_type
        req.request_body = CreateMessageRequestBody.builder() \
            .receive_id(target_id) \
            .msg_type("interactive") \
            .content(json.dumps(card, ensure_ascii=False)) \
            .build()
        resp = client.im.v2.message.create(req)
        if not resp.success():
            return False, "", f"{resp.code}: {resp.msg}"
        return True, resp.data.message_id, ""
    except Exception as e:
        return False, "", str(e)


async def lookup_user_by_phone(phone: str) -> dict | None:
    """通过手机号查询飞书用户 ID（账号绑定用）。"""
    if not phone or not feishu_enabled():
        return None
    try:
        import lark_oapi as lark
        from lark_oapi.api.contact.v3 import GetUserRequest

        client = lark.Client.builder().app_id(get_settings().feishu_app_id).app_secret(get_settings().feishu_app_secret).build()
        req = GetUserRequest.builder().user_id(phone).user_id_type("mobile").build()
        resp = client.contact.v3.user.get(req)
        if resp.success() and resp.data.user:
            return {"user_id": resp.data.user.user_id or "", "open_id": resp.data.user.open_id or ""}
    except Exception as e:
        log.warning("feishu lookup failed", phone=phone[:4] + "****", error=str(e))
    return None
