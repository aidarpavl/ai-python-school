"""Имитация клиента Firestore для тестов (считает чтения и записи)."""
import copy


class Snap:
    def __init__(self, id_, data):
        self.id, self._d = id_, data

    def to_dict(self):
        return copy.deepcopy(self._d)


class DocRef:
    def __init__(self, db, coll, id_):
        self.db, self.coll, self.id = db, coll, id_

    def set(self, data):
        self.db.writes += 1
        self.db.data.setdefault(self.coll, {})[self.id] = copy.deepcopy(data)

    def delete(self):
        self.db.data.get(self.coll, {}).pop(self.id, None)


class CollRef:
    def __init__(self, db, name):
        self.db, self.name = db, name

    def document(self, id_):
        return DocRef(self.db, self.name, id_)

    def stream(self):
        docs = self.db.data.get(self.name, {})
        self.db.reads += len(docs)
        return [Snap(k, v) for k, v in docs.items()]


class Batch:
    def __init__(self):
        self.ops = []

    def set(self, ref, data):
        self.ops.append((ref, data))

    def commit(self):
        for ref, data in self.ops:
            ref.set(data)


class FakeDB:
    def __init__(self):
        self.data, self.reads, self.writes = {}, 0, 0

    def collection(self, name):
        return CollRef(self, name)

    def batch(self):
        return Batch()
