#!/usr/bin/env python3
"""
Simple Agent System with Coordinator and Worker Agents
Works with the demo-mcp-server (weather, time, calculator)

Flow:
[You] → CoordinatorAgent (LLM reasoning)
      → WorkerAgent (executes)
      → MCP Server (performs tool)
      → WorkerAgent (returns result)
      → CoordinatorAgent (finalize)
      → [You]

"""
import asyncio
import json
from typing import Optional
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import httpx

# Ollama configuration
OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "llama3"

class MCPClientWrapper:
    """Wrapper for MCP client connection"""
    def __init__(self):
        self.session: Optional[ClientSession] = None
        self._transport_cm = None  # keep handle so we can __aexit__ it

    async def connect(self, server_script: str = "mcp_server.py"):
        """Connect to MCP server"""
        server_params = StdioServerParameters(
            command="python",
            args=[server_script],
            env=None
        )

        # stdio_client returns an async context manager
        self._transport_cm = stdio_client(server_params)

        # enter the transport context manager manually
        read_stream, write_stream = await self._transport_cm.__aenter__()

        # now create a ClientSession
        self.session = ClientSession(read_stream, write_stream)
        await self.session.__aenter__()

        # initialize the session
        await self.session.initialize()
        print("✅ Connected to MCP server\n")

    
    async def list_tools(self):
        """List available tools from MCP server"""
        response = await self.session.list_tools()
        return response.tools
    
    async def call_tool(self, tool_name: str, arguments: dict):
        """Call a tool on the MCP server"""
        print(f"📡 Calling MCP tool: {tool_name}({arguments})")
        response = await self.session.call_tool(tool_name, arguments)
        return response.content[0].text
    
    async def close(self):
        """Close the connection"""
        # Close session first
        if self.session is not None:
            await self.session.__aexit__(None, None, None)
            self.session = None

        # Then close the transport context manager
        if self._transport_cm is not None:
            await self._transport_cm.__aexit__(None, None, None)
            self._transport_cm = None

class OllamaClient:
    """Client for interacting with Ollama LLM"""
    
    @staticmethod
    async def generate(prompt: str, system_prompt: str = "") -> str:
        """Generate response from Ollama"""
        print(f"\n🤖 Calling Ollama ({OLLAMA_MODEL})...")
        
        async with httpx.AsyncClient(timeout=60.0) as client:
            try:
                response = await client.post(
                    OLLAMA_URL,
                    json={
                        "model": OLLAMA_MODEL,
                        "prompt": prompt,
                        "system": system_prompt,
                        "stream": False
                    }
                )
                response.raise_for_status()
                result = response.json()
                return result.get("response", "")
            except httpx.ConnectError:
                print("⚠️  Warning: Ollama not running. Using simulated response.")
                await asyncio.sleep(1)
                return "I understand the request and will proceed with the task."
            except Exception as e:
                print(f"⚠️  Error calling Ollama: {e}")
                return "Error generating response"

class CoordinatorAgent:
    """
    Coordinator Agent: Analyzes requests and delegates to Worker Agent
    """
    
    def __init__(self, mcp_client: MCPClientWrapper):
        self.mcp = mcp_client
        self.conversation_history = []
    
    async def process(self, user_request: str) -> dict:
        """Process user request and decide on action"""
        print("\n" + "="*70)
        print("🎯 COORDINATOR AGENT: Analyzing request...")
        print(f"   Request: {user_request}")
        print("="*70 + "\n")
        
        # Get available tools
        tools = await self.mcp.list_tools()
        tools_list = "\n".join([
            f"- {tool.name}: {tool.description}"
            for tool in tools
        ])
        
        # Build prompt for coordinator
        system_prompt = """You are a Coordinator Agent. Your job is to:
1. Analyze user requests
2. Understand available tools
3. Decide which tool to use and what arguments are needed
4. Create a clear plan for the Worker Agent

Be concise and specific about which tool and arguments to use."""

        prompt = f"""User request: "{user_request}"

Available tools from MCP server:
{tools_list}

Analyze this request and provide:
1. Which tool should be used?
2. What arguments are needed?
3. Brief reasoning

Format your response clearly."""

        # Get decision from LLM
        decision = await OllamaClient.generate(prompt, system_prompt)
        
        print("📋 Coordinator Analysis:")
        print("-" * 70)
        print(decision)
        print("-" * 70 + "\n")
        
        # Determine tool and arguments (simplified parsing)
        tool_name, arguments = self._parse_decision(user_request, tools)
        
        # Store in conversation history
        self.conversation_history.append({
            "role": "user",
            "content": user_request
        })
        self.conversation_history.append({
            "role": "coordinator",
            "content": decision
        })
        
        return {
            "decision": decision,
            "delegate_to_worker": True,
            "task": user_request,
            "tool_name": tool_name,
            "arguments": arguments,
            "tools_available": [tool.name for tool in tools]
        }
    
    def _parse_decision(self, request: str, tools: list) -> tuple:
        """
        Parse user request to determine tool and arguments
        (Simplified - in production, parse LLM response for structured output)
        """
        request_lower = request.lower()
        
        # Weather detection
        if "weather" in request_lower:
            # Extract city name
            city = self._extract_city(request)
            return ("get_weather", {"city": city})
        
        # Time detection
        elif "time" in request_lower:
            # Extract timezone
            timezone = self._extract_timezone(request)
            return ("get_time", {"timezone": timezone})
        
        # Calculator detection
        elif any(word in request_lower for word in ["calculate", "add", "multiply", "divide", "subtract", "plus", "minus", "times"]):
            # Extract operation and numbers
            operation, a, b = self._extract_calculation(request)
            return ("calculate", {"operation": operation, "a": a, "b": b})
        
        else:
            return (None, {})
    
    def _extract_city(self, request: str) -> str:
        """Extract city name from request"""
        request_lower = request.lower()
        
        # Common cities
        cities = ["tokyo", "london", "new york", "paris", "san francisco", "berlin", "sydney"]
        for city in cities:
            if city in request_lower:
                return city.title()
        
        # Try to extract from "in [city]" pattern
        if " in " in request_lower:
            parts = request_lower.split(" in ")
            if len(parts) > 1:
                city = parts[1].strip().split()[0]
                return city.title()
        
        return "Tokyo"  # Default
    
    def _extract_timezone(self, request: str) -> str:
        """Extract timezone from request"""
        request_lower = request.lower()
        
        timezone_map = {
            "tokyo": "Asia/Tokyo",
            "london": "Europe/London",
            "new york": "America/New_York",
            "paris": "Europe/Paris",
            "berlin": "Europe/Berlin",
            "sydney": "Australia/Sydney",
            "utc": "UTC"
        }
        
        for city, tz in timezone_map.items():
            if city in request_lower:
                return tz
        
        return "UTC"  # Default
    
    def _extract_calculation(self, request: str) -> tuple:
        """Extract operation and numbers from request"""
        request_lower = request.lower()
        
        # Determine operation
        if "add" in request_lower or "plus" in request_lower or "+" in request:
            operation = "add"
        elif "subtract" in request_lower or "minus" in request_lower or "-" in request:
            operation = "subtract"
        elif "multiply" in request_lower or "times" in request_lower or "*" in request:
            operation = "multiply"
        elif "divide" in request_lower or "/" in request:
            operation = "divide"
        else:
            operation = "add"
        
        # Extract numbers (simplified)
        import re
        numbers = re.findall(r'\d+\.?\d*', request)
        
        if len(numbers) >= 2:
            a = float(numbers[0])
            b = float(numbers[1])
        else:
            a, b = 10, 5  # Default
        
        return (operation, a, b)

class WorkerAgent:
    """
    Worker Agent: Executes tasks using MCP tools
    """
    
    def __init__(self, mcp_client: MCPClientWrapper):
        self.mcp = mcp_client
    
    async def execute_task(self, task: str, coordinator_result: dict) -> dict:
        """Execute task using MCP tools"""
        print("="*70)
        print("⚙️  WORKER AGENT: Executing task...")
        print(f"   Task: {task}")
        print("="*70 + "\n")
        
        tool_name = coordinator_result.get("tool_name")
        arguments = coordinator_result.get("arguments", {})
        
        if not tool_name:
            return {
                "success": False,
                "error": "No tool identified by coordinator",
                "task": task
            }
        
        try:
            # Call the MCP tool
            result = await self.mcp.call_tool(tool_name, arguments)
            
            print(f"\n✅ Tool Result:")
            print("-" * 70)
            print(result)
            print("-" * 70 + "\n")
            
            return {
                "success": True,
                "tool": tool_name,
                "arguments": arguments,
                "result": result,
                "task": task
            }
        
        except Exception as e:
            print(f"\n❌ Error executing tool: {e}\n")
            return {
                "success": False,
                "error": str(e),
                "tool": tool_name,
                "arguments": arguments,
                "task": task
            }

async def run_agent_system():
    """Main function to run the agent system"""
    print("="*70)
    print("🚀 Starting Agent System (Coordinator + Worker)")
    print("="*70 + "\n")
    
    # Initialize MCP client
    mcp_client = MCPClientWrapper()
    await mcp_client.connect("mcp_server.py")
    
    # Create agents
    coordinator = CoordinatorAgent(mcp_client)
    worker = WorkerAgent(mcp_client)
    
    # Test cases
    test_requests = [
        "What is the weather in Tokyo?",
        "What time is it in London?",
        "Calculate 10 multiplied by 5",
        "What's the weather in Paris?",
        "Add 25 and 17"
    ]
    
    for i, user_request in enumerate(test_requests, 1):
        print(f"\n{'='*70}")
        print(f"📝 TEST CASE {i}: {user_request}")
        print("="*70 + "\n")
        
        # Step 1: Coordinator processes request
        coordinator_result = await coordinator.process(user_request)
        
        print("-"*70 + "\n")
        
        # Step 2: Worker executes task (A2A Communication)
        if coordinator_result["delegate_to_worker"]:
            print("🔄 AGENT-TO-AGENT COMMUNICATION")
            print("   Coordinator → Worker: Delegating task\n")
            
            worker_result = await worker.execute_task(
                coordinator_result["task"],
                coordinator_result
            )
            
            print("="*70)
            print("✅ FINAL RESULT:")
            print(json.dumps(worker_result, indent=2))
            print("="*70)
        
        await asyncio.sleep(1)  # Brief pause between tests
    
    # Cleanup
    await mcp_client.close()
    print("\n\n🏁 Agent system completed successfully!")

async def interactive_mode():
    """Interactive mode for custom queries"""
    print("="*70)
    print("💬 Interactive Mode - Enter your own queries")
    print("="*70 + "\n")
    
    # Initialize MCP client
    mcp_client = MCPClientWrapper()
    await mcp_client.connect("mcp_server.py")
    
    # Create agents
    coordinator = CoordinatorAgent(mcp_client)
    worker = WorkerAgent(mcp_client)
    
    print("Enter your queries (or 'quit' to exit)\n")
    print("Examples:")
    print("  - What's the weather in Berlin?")
    print("  - What time is it in New York?")
    print("  - Calculate 15 divided by 3")
    print()
    
    while True:
        try:
            user_input = input("🎤 Your query: ").strip()
            
            if not user_input:
                continue
            
            if user_input.lower() in ['quit', 'exit', 'q']:
                print("\n👋 Goodbye!")
                break
            
            # Process the request
            coordinator_result = await coordinator.process(user_input)
            
            print("\n" + "-"*70)
            print("🔄 Coordinator → Worker")
            print("-"*70 + "\n")
            
            worker_result = await worker.execute_task(user_input, coordinator_result)
            
            print("\n" + "="*70)
            print("✅ RESULT:")
            print(json.dumps(worker_result, indent=2))
            print("="*70 + "\n")
        
        except KeyboardInterrupt:
            print("\n\n👋 Interrupted. Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}\n")
    
    await mcp_client.close()

async def main():
    """Main entry point"""
    print("\n" + "🎓 Simple Agent System ".center(70, "="))
    print("\nChoose mode:")
    print("  1. Demo Mode (predefined test cases)")
    print("  2. Interactive Mode (your own queries)")
    print("  3. Exit")
    
    choice = input("\nYour choice (1/2/3): ").strip()
    
    if choice == "1":
        await run_agent_system()
    elif choice == "2":
        await interactive_mode()
    elif choice == "3":
        print("👋 Goodbye!")
    else:
        print("Invalid choice. Running demo mode...")
        await run_agent_system()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\n👋 Interrupted. Goodbye!")
    except Exception as e:
        print(f"\n❌ Error: {e}")