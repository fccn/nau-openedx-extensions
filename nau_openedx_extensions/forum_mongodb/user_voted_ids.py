"""
Find the posts a user voted for with a MongoDB query.

``MongoBackend.get_user_voted_ids`` (openedx-forum up to 0.4.2, the last version with the MongoDB backend) reads
every thread and comment of the platform and filters them in Python. The LMS calls it twice for every discussion
request, through ``cc_user.retrieve()`` and ``user_to_hash``, so each discussion request reads the whole ``contents``
collection twice (fccn/nau-technical#1223). This filters in MongoDB instead and returns the same ids in the same
order.

Remove it once the forum uses the MySQL backend, which already does this with one query.
"""

import logging

log = logging.getLogger(__name__)


def get_user_voted_ids(cls, user_id, vote):  # pylint: disable=unused-argument
    """
    Return the ids of the threads and comments that ``user_id`` voted ``vote`` (``"up"`` or ``"down"``).
    """
    from forum.backends.mongodb.contents import Contents  # pylint: disable=import-error,import-outside-toplevel

    if vote not in ["up", "down"]:
        raise ValueError("Invalid vote type")

    return [content["_id"] for content in Contents().get_list(**{f"votes.{vote}": user_id})]


get_user_voted_ids._nau_user_voted_ids = True  # pylint: disable=protected-access


def install():
    """
    Replace ``MongoBackend.get_user_voted_ids``.

    Called once from ``AppConfig.ready()``. Safe to call again, and a no-op when the forum MongoDB backend is not
    installed.
    """
    try:
        from forum.backends.mongodb.api import MongoBackend  # pylint: disable=import-error,import-outside-toplevel
    except ImportError:
        log.info("Forum MongoDB backend unavailable; user voted ids fix not installed.")
        return

    current = getattr(MongoBackend, "get_user_voted_ids", None)
    if current is None:
        log.warning("MongoBackend.get_user_voted_ids not found; user voted ids fix not installed.")
        return
    if getattr(current, "_nau_user_voted_ids", False):
        return

    MongoBackend.get_user_voted_ids = classmethod(get_user_voted_ids)
    log.info("Forum MongoDB user voted ids fix installed.")
