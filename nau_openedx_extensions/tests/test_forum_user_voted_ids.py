"""
Tests for the forum MongoDB user voted ids fix.

They run against the MongoDB that ``make test`` starts, because the fix is a MongoDB query.
"""

import os
from unittest.mock import patch

import ddt
from bson import ObjectId
from django.test import TestCase
from forum.backends.mongodb.api import MongoBackend  # pylint: disable=import-error
from forum.backends.mongodb.base_model import MongoBaseModel  # pylint: disable=import-error
from pymongo import MongoClient

from nau_openedx_extensions.forum_mongodb import user_voted_ids

TEST_DATABASE = "nau_test_forum_user_voted_ids"
USER_ID = "11"


def _model_classes(cls=MongoBaseModel):
    """Return every forum MongoDB model class."""
    for subclass in cls.__subclasses__():
        yield subclass
        yield from _model_classes(subclass)


@ddt.ddt
class ForumUserVotedIdsTest(TestCase):
    """
    ``MongoBackend.get_user_voted_ids`` filters in MongoDB and returns what the forum implementation returned.
    """

    def setUp(self):
        super().setUp()
        client = MongoClient(
            host=os.environ.get("EDXAPP_TEST_MONGO_HOST", "localhost"),
            port=int(os.environ.get("EDXAPP_TEST_MONGO_PORT", "27017")),
        )
        self.addCleanup(client.close)
        self.addCleanup(client.drop_database, TEST_DATABASE)
        self.database = client[TEST_DATABASE]
        for model_class in [MongoBaseModel, *_model_classes()]:
            patcher = patch.object(model_class, "MONGODB_DATABASE", self.database)
            patcher.start()
            self.addCleanup(patcher.stop)

        self.contents = [
            self._content("CommentThread", up=[USER_ID, "2"], down=[]),
            self._content("Comment", up=["1"], down=[USER_ID]),
            self._content("Comment", up=["111", "2"], down=["1"]),
            self._content("CommentThread", up=[], down=[]),
            self._content("Comment", up=[USER_ID], down=["2"]),
            self._content("CommentThread", up=["2"], down=[USER_ID]),
        ]
        self.database["contents"].insert_many(self.contents)

    @staticmethod
    def _content(content_type, up, down):
        """Return a ``contents`` document with the given votes."""
        return {
            "_id": ObjectId(),
            "_type": content_type,
            "course_id": "course-v1:NAU+FORUM+2026",
            "votes": {"up": up, "down": down, "count": len(up) + len(down), "point": len(up) - len(down)},
        }

    def _expected(self, user_id, vote):
        """Return what the forum implementation returns: every post with the user in its votes, in order."""
        return [content["_id"] for content in self.contents if user_id in content["votes"][vote]]

    def test_installed(self):
        self.assertIs(MongoBackend.get_user_voted_ids.__func__, user_voted_ids.get_user_voted_ids)

    def test_install_is_idempotent(self):
        user_voted_ids.install()

        self.assertIs(MongoBackend.get_user_voted_ids.__func__, user_voted_ids.get_user_voted_ids)

    @ddt.data(
        (USER_ID, "up"),
        (USER_ID, "down"),
        ("1", "up"),
        ("2", "down"),
        ("999", "up"),
    )
    @ddt.unpack
    def test_returns_the_posts_voted_by_the_user(self, user_id, vote):
        voted_ids = MongoBackend.get_user_voted_ids(user_id, vote)

        self.assertEqual(voted_ids, self._expected(user_id, vote))

    def test_matches_whole_user_ids(self):
        self.assertEqual(MongoBackend.get_user_voted_ids("1", "up"), [self.contents[1]["_id"]])

    def test_rejects_an_invalid_vote(self):
        with self.assertRaises(ValueError):
            MongoBackend.get_user_voted_ids(USER_ID, "sideways")

    def test_user_to_hash_returns_the_voted_ids(self):
        self.database["users"].insert_one(
            {"_id": USER_ID, "external_id": USER_ID, "username": "learner", "default_sort_key": "date"}
        )

        user = MongoBackend.user_to_hash(USER_ID, {"complete": True})

        self.assertEqual(user["upvoted_ids"], self._expected(USER_ID, "up"))
        self.assertEqual(user["downvoted_ids"], self._expected(USER_ID, "down"))
