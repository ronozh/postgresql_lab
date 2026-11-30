"""Where vendor files come from: a FileSource turns an object key into lines.

Infrastructure, like app/db/: imports nothing from features. Services take a
FileSource and an object key; they never see a path, a bucket or a client.
"""
