"""
SafeBreach Config Functions

This module provides functions for SafeBreach configuration management,
specifically for simulator operations and infrastructure management.
"""

import os
import requests
import logging
import time
from typing import Dict, List, Optional, Any
from safebreach_mcp_core.cache_config import is_caching_enabled
from safebreach_mcp_core.secret_utils import get_secret_for_console
from safebreach_mcp_core.environments_metadata import get_api_base_url, get_api_account_id
from .config_types import get_minimal_simulator_mapping, get_full_simulator_mapping

logger = logging.getLogger(__name__)

# Global cache for simulators
simulators_cache = {}

# Configuration constants
PAGE_SIZE = 10
CACHE_TTL = 3600  # 1 hour in seconds

# Check if we're in demo mode (no API token required)
DEMO_MODE = os.environ.get('SAFEBREACH_DEMO_MODE', 'false').lower() == 'true'

# Demo data for testing without API
DEMO_SIMULATORS = [
    {
        "id": "1",
        "name": "Demo Simulator 1",
        "isConnected": True,
        "isEnabled": True,
        "version": "1.0.0",
        "osType": "Linux",
        "critical": False,
        "labels": ["demo", "test"]
    },
    {
        "id": "2", 
        "name": "Demo Simulator 2",
        "isConnected": False,
        "isEnabled": True,
        "version": "1.1.0",
        "osType": "Windows",
        "critical": True,
        "labels": ["production"]
    }
]


def sb_get_console_simulators(
    console: str = "default",
    status_filter: Optional[str] = None,
    name_filter: Optional[str] = None,
    label_filter: Optional[str] = None,
    os_type_filter: Optional[str] = None,
    critical_only: Optional[bool] = None,
    order_by: str = "name",
    order_direction: str = "asc"
) -> Dict[str, Any]:
    """
    Get filtered list of Safebreach simulators for a given console.
    
    Args:
        console: SafeBreach console name
        status_filter: Filter by status ('connected', 'disconnected', 'enabled', 'disabled')
        name_filter: Filter by simulator name (partial match)
        label_filter: Filter by simulator labels (partial match)
        os_type_filter: Filter by OS type
        critical_only: Filter for critical simulators only
        order_by: Field to order by ('name', 'id', 'version', 'isConnected', 'isEnabled')
        order_direction: Order direction ('asc' or 'desc')
        
    Returns:
        Dict containing filtered simulators, total count, and applied filters
    """
    # Validate order_by parameter
    valid_order_by = ['name', 'id', 'version', 'isConnected', 'isEnabled']
    if order_by not in valid_order_by:
        raise ValueError(f"Invalid order_by parameter '{order_by}'. Valid values are: {', '.join(valid_order_by)}")
    
    # Validate order_direction parameter
    valid_order_direction = ['asc', 'desc']
    if order_direction not in valid_order_direction:
        raise ValueError(f"Invalid order_direction parameter '{order_direction}'. Valid values are: {', '.join(valid_order_direction)}")
    
    # Validate status_filter parameter
    if status_filter is not None:
        valid_status_filters = ['connected', 'disconnected', 'enabled', 'disabled']
        if status_filter.lower() not in valid_status_filters:
            raise ValueError(f"Invalid status_filter parameter '{status_filter}'. Valid values are: {', '.join(valid_status_filters)}")
    
    try:
        # Get all simulators from cache or API
        all_simulators = _get_all_simulators_from_cache_or_api(console)
        
        # Apply filters
        filtered_simulators = _apply_simulator_filters(
            all_simulators,
            status_filter=status_filter,
            name_filter=name_filter,
            label_filter=label_filter,
            os_type_filter=os_type_filter,
            critical_only=critical_only
        )
        
        # Apply ordering
        ordered_simulators = _apply_simulator_ordering(
            filtered_simulators,
            order_by=order_by,
            order_direction=order_direction
        )
        
        # Track applied filters
        applied_filters = {}
        if status_filter:
            applied_filters['status_filter'] = status_filter
        if name_filter:
            applied_filters['name_filter'] = name_filter
        if label_filter:
            applied_filters['label_filter'] = label_filter
        if os_type_filter:
            applied_filters['os_type_filter'] = os_type_filter
        if critical_only is not None:
            applied_filters['critical_only'] = critical_only
            
        return {
            "simulators": ordered_simulators,
            "total_count": len(ordered_simulators),
            "applied_filters": applied_filters,
            "console": console
        }
    except Exception as e:
        logger.error(f"Error getting simulators for console '{console}': {str(e)}")
        raise


def sb_get_simulator_details(simulator_id: str, console: str = "default") -> Dict[str, Any]:
    """
    Get detailed information about a specific simulator.
    
    Args:
        simulator_id: The ID of the simulator
        console: SafeBreach console name
        
    Returns:
        Dict containing detailed simulator information
    """
    if DEMO_MODE:
        for sim in DEMO_SIMULATORS:
            if sim['id'] == simulator_id:
                return {"simulator": sim, "console": console}
        raise ValueError(f"Simulator with ID '{simulator_id}' not found in demo mode")
    
    try:
        # Get API details
        apitoken = get_secret_for_console(console)
        base_url = get_api_base_url(console, 'config')
        account_id = get_api_account_id(console)

        api_url = f"{base_url}/api/config/v1/accounts/{account_id}/nodes/{simulator_id}"
        headers = {"Content-Type": "application/json", "x-apitoken": apitoken}
        
        logger.info(f"Fetching simulator details for ID '{simulator_id}' from console '{console}'")
        response = requests.get(api_url, headers=headers, timeout=120)
        response.raise_for_status()
        
        response_data = response.json()
        api_data = response_data.get('data', {})
        
        # Map to full format
        simulator_details = get_full_simulator_mapping(api_data)
        
        return {
            "simulator": simulator_details,
            "console": console
        }
    except Exception as e:
        logger.error(f"Error getting simulator details for ID '{simulator_id}' from console '{console}': {str(e)}")
        raise


def _get_all_simulators_from_cache_or_api(console: str) -> List[Dict[str, Any]]:
    """
    Get all simulators from cache or API.
    
    Args:
        console: SafeBreach console name
        
    Returns:
        List of simulator dictionaries
    """
    # Demo mode - return mock data
    if DEMO_MODE:
        logger.info(f"Demo mode: Returning {len(DEMO_SIMULATORS)} mock simulators for console '{console}'")
        return DEMO_SIMULATORS
    
    cache_key = f"simulators_{console}"
    current_time = time.time()

    # Check cache first (only if caching is enabled)
    if is_caching_enabled() and cache_key in simulators_cache:
        data, timestamp = simulators_cache[cache_key]
        if current_time - timestamp < CACHE_TTL:
            logger.info(f"Retrieved {len(data)} simulators from cache for console '{console}'")
            return data
    
    # Cache miss or expired - fetch from API using EXACT same pattern as original
    try:
        apitoken = get_secret_for_console(console)
        base_url = get_api_base_url(console, 'config')
        account_id = get_api_account_id(console)

        api_url = f"{base_url}/api/config/v1/accounts/{account_id}/nodes?details=true&deleted=false&assets=false&impersonatedUsers=false&includeProxies=false&deployments=false"

        headers = {"Content-Type": "application/json",
                    "x-apitoken": apitoken}
        
        logger.info(f"Fetching simulators from API for console '{console}'")
        response = requests.get(api_url, headers=headers, timeout=120)
        response.raise_for_status()
        
        try:
            response_data = response.json()
            api_data = response_data.get('data', [])
        except ValueError as e:
            logger.error("Failed to parse simulators response for console %s: %s", console, str(e))
            api_data = []
        
        # Map the raw API data to our standardized format - same pattern as original
        simulators = []
        for simulator in api_data:
            logger.info("Adding simulator %s to the return list", simulator['name'])
            simulators.append(get_minimal_simulator_mapping(simulator))

        # Cache the result (only if caching is enabled)
        if is_caching_enabled():
            simulators_cache[cache_key] = (simulators, current_time)

        logger.info(f"Fetched {len(simulators)} simulators from API for console '{console}'")
        return simulators
        
    except Exception as e:
        logger.error(f"Failed to fetch simulators from API for console '{console}': {str(e)}")
        raise


def _apply_simulator_filters(
    simulators: List[Dict[str, Any]],
    status_filter: Optional[str] = None,
    name_filter: Optional[str] = None,
    label_filter: Optional[str] = None,
    os_type_filter: Optional[str] = None,
    critical_only: Optional[bool] = None
) -> List[Dict[str, Any]]:
    """
    Apply filters to a list of simulators.
    
    Args:
        simulators: List of simulator dictionaries
        status_filter: Filter by status
        name_filter: Filter by name
        label_filter: Filter by labels
        os_type_filter: Filter by OS type
        critical_only: Filter for critical simulators only
        
    Returns:
        Filtered list of simulators
    """
    filtered = simulators.copy()
    
    if status_filter:
        status_filter = status_filter.lower()
        if status_filter == 'connected':
            filtered = [s for s in filtered if s.get('isConnected', False)]
        elif status_filter == 'disconnected':
            filtered = [s for s in filtered if not s.get('isConnected', False)]
        elif status_filter == 'enabled':
            filtered = [s for s in filtered if s.get('isEnabled', False)]
        elif status_filter == 'disabled':
            filtered = [s for s in filtered if not s.get('isEnabled', False)]
    
    if name_filter:
        name_filter_lower = name_filter.lower()
        filtered = [s for s in filtered if name_filter_lower in s.get('name', '').lower()]
    
    if label_filter:
        label_filter_lower = label_filter.lower()
        filtered = [s for s in filtered if any(label_filter_lower in label.lower() for label in s.get('labels', []))]
    
    if os_type_filter:
        os_type_filter_lower = os_type_filter.lower()
        filtered = [s for s in filtered if os_type_filter_lower in s.get('osType', '').lower()]
    
    if critical_only is not None:
        filtered = [s for s in filtered if s.get('critical', False) == critical_only]
    
    return filtered


def _apply_simulator_ordering(
    simulators: List[Dict[str, Any]],
    order_by: str = "name",
    order_direction: str = "asc"
) -> List[Dict[str, Any]]:
    """
    Apply ordering to a list of simulators.
    
    Args:
        simulators: List of simulator dictionaries
        order_by: Field to order by
        order_direction: Order direction
        
    Returns:
        Ordered list of simulators
    """
    reverse = order_direction.lower() == 'desc'
    
    if order_by == 'id':
        return sorted(simulators, key=lambda x: x.get('id', ''), reverse=reverse)
    elif order_by == 'version':
        return sorted(simulators, key=lambda x: x.get('version', ''), reverse=reverse)
    else:
        return sorted(simulators, key=lambda x: str(x.get(order_by, '')), reverse=reverse)
