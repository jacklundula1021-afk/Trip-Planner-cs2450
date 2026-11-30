class User:
    def __init__(
        self,
        userId: int,
        username: str = "",
        name: str = "",
    ) -> None:
        self.userId = userId
        self.username = username
        self.name = name
