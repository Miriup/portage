# Copyright 2024 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

import os
import sys
import importlib
from portage.tests import TestCase


class TestCachePath(TestCase):
    """Test PORTAGE_CACHE_PATH environment variable override"""

    def testCachePathDefault(self):
        """Test that CACHE_PATH uses default value when env var is not set"""
        # Remove PORTAGE_CACHE_PATH from environment if it exists
        env_backup = os.environ.pop("PORTAGE_CACHE_PATH", None)

        try:
            # Reload the const module to pick up the change
            import portage.const
            if "portage.const" in sys.modules:
                importlib.reload(portage.const)

            # Test default value
            from portage.const import CACHE_PATH
            self.assertEqual(CACHE_PATH, "var/cache/edb")
        finally:
            # Restore environment
            if env_backup is not None:
                os.environ["PORTAGE_CACHE_PATH"] = env_backup

    def testCachePathOverride(self):
        """Test that CACHE_PATH respects PORTAGE_CACHE_PATH environment variable"""
        # Set custom PORTAGE_CACHE_PATH
        custom_path = "custom/cache/path"
        env_backup = os.environ.get("PORTAGE_CACHE_PATH")
        os.environ["PORTAGE_CACHE_PATH"] = custom_path

        try:
            # Reload the const module to pick up the change
            import portage.const
            if "portage.const" in sys.modules:
                importlib.reload(portage.const)

            # Test custom value
            from portage.const import CACHE_PATH
            self.assertEqual(CACHE_PATH, custom_path)
        finally:
            # Restore environment
            if env_backup is not None:
                os.environ["PORTAGE_CACHE_PATH"] = env_backup
            else:
                os.environ.pop("PORTAGE_CACHE_PATH", None)

    def testCachePathReadOnlyVDBScenario(self):
        """Test CACHE_PATH override for read-only VDB scenarios (e.g., user namespaces)"""
        # Simulate a read-only VDB scenario where cache needs to be elsewhere
        readonly_cache_path = "/tmp/portage/cache"
        env_backup = os.environ.get("PORTAGE_CACHE_PATH")
        os.environ["PORTAGE_CACHE_PATH"] = readonly_cache_path

        try:
            # Reload the const module to pick up the change
            import portage.const
            if "portage.const" in sys.modules:
                importlib.reload(portage.const)

            # Test that the override works for absolute paths
            from portage.const import CACHE_PATH
            self.assertEqual(CACHE_PATH, readonly_cache_path)
        finally:
            # Restore environment
            if env_backup is not None:
                os.environ["PORTAGE_CACHE_PATH"] = env_backup
            else:
                os.environ.pop("PORTAGE_CACHE_PATH", None)
