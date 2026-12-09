#!/bin/bash
launchctl bootout "gui/$(id -u)/com.local.jobradar" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/com.local.jobradar.plist"
echo 'Automatic scans disabled. Database retained.'
