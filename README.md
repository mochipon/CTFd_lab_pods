# CTFd Lab Pods Plugin

A comprehensive plugin for CTFd that enables management and assignment of isolated lab environments to teams in network-centric Capture the Flag competitions.

## Overview

In network-centric CTFs, each team typically receives their own isolated "lab pod"—a dedicated sandbox containing challenge services and supporting infrastructure. Since navigation information, hostnames, and credentials differ between teams, this plugin provides first-class support for managing these environments within CTFd.

## Features

### Administrative Features
- **Pod Management**: Create, update, and delete lab pods through an intuitive web interface
- **Team Assignment**: Assign pods to teams with automatic constraint validation
- **Flexible Pod IDs**: Support for both auto-generated and custom pod identifiers
- **Global Instructions**: Publish shared markdown instructions with automatic token substitution

### User Features
- **Pod-Aware Instructions**: Automatically substitute `:pod_id:` tokens in content
- **Internationalization**: Multi-language support (English/Japanese) for the user interface
- **Responsive Design**: Modern Bootstrap-based UI that works across devices

### Developer Features
- **Plugin API**: Helper functions `get_team_pod_id()` and `substitute_pod_tokens()` for other plugins

## Installation

1. Clone this repository into your CTFd plugins directory:
```bash
cd /path/to/CTFd/plugins/
git clone https://github.com/mochipon/CTFd_lab_pods.git
```

2. Restart your CTFd instance to activate the plugin

3. Navigate to the admin panel and access "Pods" from the navigation menu

## Usage

### For Administrators

1. **Creating Pods**: Use the admin interface to create pods with optional custom IDs
2. **Team Assignment**: Assign pods to teams using the dropdown selector
3. **Content Management**: Create global instructions using markdown with `:pod_id:` placeholders
4. **Bulk Operations**: Efficiently manage multiple pods through the table interface

### For Competitors

1. Navigate to the "Pod Information" page from the user menu
2. View your team's assigned pod information and instructions
3. All `:pod_id:` tokens in instructions are automatically replaced with your pod number

### For Plugin Developers

```python
from CTFd.plugins.CTFd_lab_pods import get_team_pod_id, substitute_pod_tokens

# Get the current user's pod ID
pod_id = get_team_pod_id()

# Substitute tokens in content
content = "Connect to server-:pod_id:.lab.local"
processed = substitute_pod_tokens(content, pod_id)
# Result: "Connect to server-42.lab.local"
```

## API Reference

### Functions

- `get_team_pod_id(team: Teams | None = None) -> int | None`: Get pod ID for a team
- `substitute_pod_tokens(text: str, pod_id: int) -> str`: Replace tokens in text

## License

This project is licensed under the Apache License Version 2 License - see the [LICENSE](LICENSE) file for details.

## Compatibility

- **CTFd Version**: 3.0+
- **Python Version**: 3.11+