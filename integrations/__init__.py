"""Optional adapters that make Optic more capable without changing its promises.

Step 1 stays offline. Raw documents are not written to disk in the clear.
Stored reports stay redacted. Public lookups run only for identities the user
has already confirmed, or for the user's own website and domain.

Each adapter degrades to a no-op when its library or data file is absent, so
the existing CLI and Hermes tools keep working on a bare install.
"""
