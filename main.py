import asyncio
import random
from typing import List, Dict

from astrbot.api import logger
from astrbot.api.event import filter
from astrbot.api.star import Context, Star
from astrbot.core.config.astrbot_config import AstrBotConfig
from astrbot.core.message.components import Face
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
    AiocqhttpMessageEvent,
)


class PluginConfig:
    """插件配置管理类"""
    def __init__(self, config: AstrBotConfig, context: Context):
        # 从 AstrBot 总配置中读取本插件的配置（如果没有则使用默认值）
        plugin_config = config.get("astrbot_plugin_target_emoji", {})
        
        self.target_qq_ids: List[int] = plugin_config.get("target_qq_ids", [])
        self.emotions_mapping_list: List[Dict] = plugin_config.get("emotions_mapping_list", [{"emotion": "默认", "emoji_ids": [144]}])
        self.max_emoji_count: int = plugin_config.get("max_emoji_count", 3)
        self.emoji_interval: float = plugin_config.get("emoji_interval", 0.5)
        self.emoji_like_prob: float = plugin_config.get("emoji_like_prob", 1.0)

    def get_emoji_ids(self, emotion: str = "默认", need_count: int = 1) -> List[int]:
        """根据情绪获取随机表情ID"""
        target_emojis = []
        for item in self.emotions_mapping_list:
            if item.get("emotion") == emotion:
                target_emojis = item.get("emoji_ids", [])
                break
        
        if not target_emojis:
            target_emojis = [144]  # 默认微笑
            
        # 随机抽取
        count = min(need_count, self.max_emoji_count, len(target_emojis))
        return random.sample(target_emojis, count)


class TargetEmojiPlugin(Star):
    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.cfg = PluginConfig(config, context)

    async def _emoji_like(
        self,
        event: AiocqhttpMessageEvent,
        emoji_ids: list[int],
    ):
        """底层贴表情实现"""
        message_id = event.message_obj.message_id
        emoji_ids = emoji_ids[: self.cfg.max_emoji_count]
        
        for emoji_id in set(emoji_ids):
            try:
                await event.bot.set_msg_emoji_like(
                    message_id=message_id,
                    emoji_id=emoji_id,
                    set=True,
                )
            except Exception as e:
                logger.warning(f"贴表情失败: {e}")
            
            await asyncio.sleep(self.cfg.emoji_interval)

    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def on_message(self, event: AiocqhttpMessageEvent):
        """群消息主监听逻辑"""
        # 1. 如果是@机器人或命令，跳过
        if event.is_at_or_wake_command:
            return

        # 2. 获取发送者QQ号
        try:
            sender_qq = event.sender.user_id
        except AttributeError:
            # 兼容不同版本，尝试直接获取
            sender_qq = getattr(event, 'user_id', None)
        
        if not sender_qq:
            return

        # 3. 核心判断：如果不是目标QQ号，直接退出
        if sender_qq not in self.cfg.target_qq_ids:
            return

        # 4. 是目标QQ号，开始执行贴表情逻辑
        logger.info(f"检测到目标QQ号 {sender_qq} 发消息，准备贴表情")

        # 逻辑A：如果对方发了表情，跟随他的表情
        chain = event.get_messages()
        emoji_ids = [seg.id for seg in chain if isinstance(seg, Face)]
        
        if emoji_ids and random.random() < self.cfg.emoji_like_prob:
            await self._emoji_like(event, emoji_ids)
            return

        # 逻辑B：如果对方没发表情，贴我们配置好的默认表情
        if random.random() < self.cfg.emoji_like_prob:
            default_emojis = self.cfg.get_emoji_ids(need_count=self.cfg.max_emoji_count)
            await self._emoji_like(event, default_emojis)