"""In-memory directory of accounts and topics."""


class Directory:
    def __init__(self, accounts=None, topics=None):
        self.accounts = dict(accounts or {})
        self.topics = dict(topics or {})

    def account(self, user_id):
        return self.accounts.get(user_id)

    def list_accounts(self):
        return [self.accounts[key] for key in sorted(self.accounts)]

    def topic(self, topic_id):
        return self.topics.get(topic_id)

    def topics_for(self, user_id):
        return [self.topics[key] for key in sorted(self.topics)
                if self.topics[key]["userId"] == user_id]
