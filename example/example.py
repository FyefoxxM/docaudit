import os

def greet(name):
    """Return a greeting."""
    return f"Hello {name}! {os.getenv('APP_SUFFIX', '')}"
