#!/usr/bin/env python3
"""
Simple MCP Server with weather, time, and calculator tools
"""
import asyncio
import json
from datetime import datetime
from random import randint, choice
from mcp.server.models import InitializationOptions
import mcp.types as types
from mcp.server import NotificationOptions, Server
import mcp.server.stdio

# Create server instance
server = Server("demo-mcp-server")

@server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    """List available tools"""
    return [
        types.Tool(
            name="get_weather",
            description="Get current weather for a city",
            inputSchema={
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "City name"
                    }
                },
                "required": ["city"]
            }
        ),
        types.Tool(
            name="get_time",
            description="Get current time in a timezone",
            inputSchema={
                "type": "object",
                "properties": {
                    "timezone": {
                        "type": "string",
                        "description": "Timezone (e.g., 'America/New_York', 'Europe/London')"
                    }
                },
                "required": ["timezone"]
            }
        ),
        types.Tool(
            name="calculate",
            description="Perform basic math calculation",
            inputSchema={
                "type": "object",
                "properties": {
                    "operation": {
                        "type": "string",
                        "description": "Math operation: add, subtract, multiply, divide"
                    },
                    "a": {"type": "number", "description": "First number"},
                    "b": {"type": "number", "description": "Second number"}
                },
                "required": ["operation", "a", "b"]
            }
        )
    ]

@server.call_tool()
async def handle_call_tool(
    name: str, arguments: dict | None
) -> list[types.TextContent | types.ImageContent | types.EmbeddedResource]:
    """Handle tool execution"""
    
    if name == "get_weather":
        city = arguments.get("city", "Unknown")
        # Simulate weather data
        weather_data = {
            "city": city,
            "temperature": randint(10, 40),
            "condition": choice(["Sunny", "Cloudy", "Rainy", "Windy"]),
            "humidity": randint(40, 80)
        }
        return [types.TextContent(
            type="text",
            text=json.dumps(weather_data, indent=2)
        )]
    
    elif name == "get_time":
        timezone = arguments.get("timezone", "UTC")
        # Get current time
        current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        time_data = {
            "timezone": timezone,
            "time": current_time
        }
        return [types.TextContent(
            type="text",
            text=json.dumps(time_data, indent=2)
        )]
    
    elif name == "calculate":
        operation = arguments.get("operation")
        a = arguments.get("a")
        b = arguments.get("b")
        
        operations = {
            "add": a + b,
            "subtract": a - b,
            "multiply": a * b,
            "divide": a / b if b != 0 else "Error: Division by zero"
        }
        
        result = operations.get(operation, "Error: Unknown operation")
        return [types.TextContent(
            type="text",
            text=json.dumps({"result": result}, indent=2)
        )]
    
    else:
        raise ValueError(f"Unknown tool: {name}")

async def main():
    """Run the MCP server using stdio transport"""
    async with mcp.server.stdio.stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            InitializationOptions(
                server_name="demo-mcp-server",
                server_version="1.0.0",
                capabilities=server.get_capabilities(
                    notification_options=NotificationOptions(),
                    experimental_capabilities={},
                ),
            ),
        )

if __name__ == "__main__":
    asyncio.run(main())
