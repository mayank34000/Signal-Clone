from pydantic import BaseModel, Field, field_validator


class ReactionCreateRequest(BaseModel):
    emoji: str = Field(min_length=1, max_length=32)

    @field_validator("emoji")
    @classmethod
    def emoji_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Emoji cannot be blank")
        return value


class ReactionSummaryResponse(BaseModel):
    emoji: str
    count: int
    reacted_by_me: bool


class ReactionMutationResponse(BaseModel):
    message_id: str
    reactions: list[ReactionSummaryResponse]
    my_reaction: str | None
    reaction_version: int
