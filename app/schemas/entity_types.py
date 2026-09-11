import enum


class EntityType(str, enum.Enum):
    USER = "user"
    TEAM = "team"
    PROJECT = "project"
    TICKET = "ticket"
    COMMENT = "comment"