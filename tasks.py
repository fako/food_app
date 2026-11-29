"""
The workspace's own invoke namespace.
"""
from invoke.collection import Collection

from cli import web


namespace = Collection()
namespace.add_collection(Collection.from_module(web), name="web")
