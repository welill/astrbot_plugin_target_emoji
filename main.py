import asyncio
import random
import re
from typing import List, Dict

from astrbot.api import logger
from astrbot.api.event import filter
from astrbot.api.star import Context, Star
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
    AiocqhttpMessageEvent,
)


class PluginConfig:
    """插件配置管理类"""
    def __init__(self, context: Context):
        self.plugin_config = {}
        try:
            if hasattr(context, 'config'):
                self.plugin_config = context.config
            elif hasattr(context, 'astrbot_config'):
                self.plugin_config = context.astrbot_config.get("astrbot_plugin_target_emoji", {})
        except Exception as e:
            logger.warning(f"读取配置失败: {e}")
        self._parse_config()

    def _parse_config(self):
        # 1. 解析目标QQ号
        raw_qq_list = self._get("target_qq_ids", [])
        self.target_qq_ids: List[int] = []
        for item in raw_qq_list:
            # 支持直接写整数、字符串，或用空白/逗号分隔的数字串
            if isinstance(item, int):
                self.target_qq_ids.append(item)
                continue
            if isinstance(item, str):
                s = item.strip()
                # 如果整串是数字
                if s.isdigit():
                    self.target_qq_ids.append(int(s))
                    continue
                # 否则尝试按空白或逗号拆分
                parts = re.split(r"[\s,，]+", s)
                for p in parts:
                    if p.isdigit():
                        self.target_qq_ids.append(int(p))
                continue
            # 其它可转换类型的兜底处理
            try:
                self.target_qq_ids.append(int(item))
            except Exception:
                continue
        
        # 2. 解析表情列表 (只取第一组表情即可)
        raw_mapping = self._get("emotions_mapping_list", [])
        self.emoji_pool: List[int] = [144]  # 默认微笑
        for entry in raw_mapping:
            # 支持 dict 类型的配置（例如 YAML 中的 {emotion: "默认", emoji_ids: [144, 174] }）
            if isinstance(entry, dict):
                ids = []
                if "emoji_ids" in entry and isinstance(entry["emoji_ids"], (list, tuple)):
                    for v in entry["emoji_ids"]:
                        try:
                            ids.append(int(v))
                        except Exception:
                            continue
                elif "emoji_ids" in entry and isinstance(entry["emoji_ids"], str):
                    parts = re.split(r"[\s,，]+", entry["emoji_ids"].strip())
                    for p in parts:
                        if p.isdigit():
                            ids.append(int(p))
                if ids:
                    self.emoji_pool = ids
                    break

            # 支持字符串格式："名字: 144 174" 或使用全角冒号
            if isinstance(entry, str):
                sep = '：' if '：' in entry else ':'
                if sep in entry:
                    try:
                        _, id_part = entry.split(sep, 1)
                        parts = re.split(r"[\s,，]+", id_part.strip())
                        ids = [int(x) for x in parts if x.isdigit()]
                        if ids:
                            self.emoji_pool = ids
                            break
                    except Exception:
                        continue

        # 3. 基础设置
        self.max_emoji_count: int = self._get("max_emoji_count", 3)
        self.emoji_interval: float = self._get("emoji_interval", 0.5)

    def _get(self, key: str, default):
        return self.plugin_config.get(key, default)

    def get_random_emojis(self) -> List[int]:
        """从表情池里随机拿几个表情"""
        count = min(self.max_emoji_count, len(self.emoji_pool))
        return random.sample(self.emoji_pool, count)


class TargetEmojiPlugin(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self.cfg = PluginConfig(context)
        logger.info(f"特定人贴表情已启动！目标列表: {self.cfg.target_qq_ids}")

    async def _emoji_like(self, event: AiocqhttpMessageEvent, emoji_ids: list[int]):
        """真正执行贴表情"""
        message_id = event.message_obj.message_id
        for emoji_id in set(emoji_ids):
            try:
                # 尝试调用贴表情API
                await event.bot.set_msg_emoji_like(
                    message_id=message_id,
                    emoji_id=emoji_id,
                    set=True,
                )
                logger.info(f"成功贴出表情: {emoji_id}")
            except Exception as e:
                logger.error(f"贴表情失败: {e}")
            await asyncio.sleep(self.cfg.emoji_interval)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def on_message(self, event: AiocqhttpMessageEvent):
        """主逻辑：只要是目标说话，就贴"""
        if event.is_at_or_wake_command:
            return

        # 获取QQ号
        try:
            sender_qq = event.sender.user_id
        except:
            sender_qq = getattr(event, 'user_id', None)
        
        if not sender_qq:
            return

        # 打印日志，方便调试
        logger.info(f"收到消息 - 发送者QQ: {sender_qq}, 目标列表: {self.cfg.target_qq_ids}")

        # 判断是否在列表里
        if sender_qq not in self.cfg.target_qq_ids:
            return

        # 是目标！直接贴表情！
        logger.info(f"命中目标 {sender_qq}，开始贴表情！")
        emojis = self.cfg.get_random_emojis()
        await self._emoji_like(event, emojis)