import sys
import tempfile
from pathlib import Path
from openminion.modules.session.storage.store import SQLiteSessionStore

# Test for leak of temporary directory for :memory: SQLiteSessionStore

def check_temp_root_cleanup():
    store = SQLiteSessionStore(":memory:")
    temp_root = store._temp_root
    # Check it exists immediately after creation
    before_exists = temp_root.exists() and temp_root.name.startswith("openminion-session-store-")
    # Close the store (should cleanup temp_root)
    store.close()
    # Check if temp_root directory was removed
    after_exists = temp_root.exists()
    
    if before_exists and not after_exists:
        print(f"FIXED: Temporary directory {temp_root} removed on close")
        return 0
    else:
        print(f"BUG: Temporary directory {temp_root} still exists after close")
        return 1

exit_code = check_temp_root_cleanup()
sys.exit(exit_code)
