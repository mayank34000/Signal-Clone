from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class DirectConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_user_id: int = Field(gt=0)


class ConversationParticipantResponse(BaseModel):
    user_id: int
    username: str
    display_name: str
    avatar_url: str | None


class ConversationMemberResponse(ConversationParticipantResponse):
    role: str
    joined_at: datetime


class ConversationResponse(BaseModel):
    id: int
    conversation_type: Literal["direct", "group"]
    group_name: str | None
    created_at: datetime
    updated_at: datetime
    member_count: int
    other_participant: ConversationParticipantResponse | None = None
