import asyncio
import random
from typing import List, Dict

from astrbot.api import logger
from astrbot.api.event import filter
from astrbot.api.star import Context, Star
from astrbot.core.message.components import Face
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
    AiocqhttpMessageEvent,
)


class PluginConfig:
    """插件配置管理类"""
    def __init__(self, context: Context):
        # 1. 尝试从 context 中获取 AstrBot 传入的配置
        self.plugin_config = {}
        try:
            if hasattr(context, 'config'):
                self.plugin_config = context.config
            elif hasattr(context, 'astrbot_config'):
                # 兼容不同版本的获取方式
                self.plugin_config = context.astrbot_config.get("astrbot_plugin_target_emoji", {})
        except Exception as e:
            logger.warning(f"读取配置失败，将使用默认值: {e}")

        # 2. 解析配置
        self._parse_config()

    def _parse_config(self):
        """解析并格式化各项配置"""
        # 解析目标QQ号 (把字符串转成int)
        raw_qq_list = self._get("target_qq_ids", [])
        self.target_qq_ids: List[int] = []
        for qq_str in raw_qq_list:
            try:
                self.target_qq_ids.append(int(qq_str.strip()))
            except (ValueError, TypeError):
                continue
        
        # 解析表情映射表
        raw_mapping = self._get("emotions_mapping_list", [])
        self.emotions_mapping: Dict[str, List[int]] = self._parse_emotion_mapping(raw_mapping)
        
        # 基础配置
        self.max_emoji_count: int = self._get("max_emoji_count", 3)
        self.emoji_interval: float = self._get("emoji_interval", 0.5)
        self.emoji_follow_prob: float = self._get("emoji_follow_prob", 0.8)
        self.emoji_like_prob: float = self._get("emoji_like_prob", 1.0)

    def _parse_emotion_mapping(self, raw_list: List[str]) -> Dict[str, List[int]]:
        """解析 "情绪：ID1 ID2" 格式的字符串"""
        mapping = {}
        for line in raw_list:
            if not line or "：" not in line:
                continue
            try:
                # 分割中文冒号
                emotion_part, id_part = line.split("：", 1)
                emotion = emotion_part.strip()
                # 分割空格并转成int
                ids = [int(x.strip()) for x in id_part.strip().split() if x.strip().isdigit()]
                if emotion and ids:
                    mapping[emotion] = ids
            except Exception as e:
                logger.debug(f"解析表情映射行失败 '{line}': {e}")
                continue
        
        # 确保有默认值
        if not mapping:
            mapping["默认"] = [144]
        return mapping

    def _get(self, key: str, default):
        """安全获取配置值的辅助方法"""
        return self.plugin_config.get(key, default)

    def get_emoji_ids(self, emotion: str = "默认", need_count: int = 1) -> List[int]:
        """根据情绪获取随机表情ID"""
        target_emojis = self.emotions_mapping.get(emotion, [])
        
        if not target_emojis:
            # 如果找不到对应情绪，用第一个情绪的表情
            target_emojis = next(iter(self.emotions_mapping.values()), [144])
            
        count = min(need_count, self.max_emoji_count, len(target_emojis))
        if count <= 0:
            return []
        return random.sample(target_emojis, count)


class TargetEmojiPlugin(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self.cfg = PluginConfig(context)
        logger.info(f"特定人贴表情插件加载成功，当前目标QQ号: {self.cfg.target_qq_ids}")

    async def _emoji_like(
        self,
        event: AiocqhttpMessageEvent,
        emoji_ids: list[int],
    ):
        """底层贴表情实现"""
        if not emoji_ids:
            return
            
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
        if event.is_at_or_wake_command:
            return

        # 获取发送者QQ号
        try:
            sender_qq = event.sender.user_id
        except AttributeError:
            sender_qq = getattr(event, 'user_id', None)
        
        if not sender_qq:
            return

        # 核心判断
        if sender_qq not in self.cfg.target_qq_ids:
            return

        logger.info(f"检测到目标QQ号 {sender_qq} 发消息")

        # 逻辑1：如果对方发了表情，跟随
        chain = event.get_messages()
        emoji_ids = [seg.id for seg in chain if isinstance(seg, Face)]
        
        if emoji_ids and random.random() < self.cfg.emoji_follow_prob:
            await self._emoji_like(event, emoji_ids)
            return

        # 逻辑2：如果对方没发表情，贴配置好的默认表情
        if random.random() < self.cfg.emoji_like_prob:
            default_emojis = self.cfg.get_emoji_ids("默认", need_count=self.cfg.max_emoji_count)
            await self._emoji_like(event, default_emojis)