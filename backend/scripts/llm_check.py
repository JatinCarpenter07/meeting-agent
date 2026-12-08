from pydantic import BaseModel

from app.agents.llm import structured_call


class Ping(BaseModel):
    answer: str


print(structured_call(Ping, "You reply briefly.", "Set answer to the word ok."))