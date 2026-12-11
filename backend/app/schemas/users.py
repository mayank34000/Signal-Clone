from pydantic import BaseModel


class UserSearchResponse(BaseModel):
    id: int
    username: str
    display_name: str
    avatar_url: str | None
