from beanie import PydanticObjectId
from pydantic import BaseModel


class UserOut(BaseModel):
    id: PydanticObjectId
    email: str
    name: str
    demo: bool = False
