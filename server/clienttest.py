import asyncio
import os
import json
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from openai import OpenAI
from dotenv import load_dotenv
from pathlib import Path

# Charger les variables d'environnement avec le bon chemin
env_path = Path(__file__).parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

# Alternative plus simple qui fonctionne aussi
load_dotenv(dotenv_path='.env', override=True)

# Afficher la clé DeepSeek pour vérification
print(f"🔑 DeepSeek API Key chargée: {'✅' if os.getenv('DEEPSEEK_API_KEY') else '❌'}")
if os.getenv('DEEPSEEK_API_KEY'):
    key = os.getenv('DEEPSEEK_API_KEY')
    print(f"🔑 Clé: {key[:10]}...{key[-4:]}")

class MCPAgent:
    def __init__(self, client, session):
        self.client = client
        self.session = session
        self.tools = []
        self.system_message = "Tu es un agent DevOps qui aide à diagnostiquer et corriger des erreurs CI/CD pour les GitHub Actions. " \
        "Tu as accès à des outils MCP pour interagir avec GitHub, analyser et corriger les pipelines CI/CD."
    
    def set_tools(self, tools):
        """Configurer les outils disponibles"""
        self.tools = tools
    
    def format_tools_for_openai(self):
        """Convertir les outils MCP au format OpenAI"""
        openai_tools = []
        for tool in self.tools:
            openai_tool = {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": {
                        "type": "object",
                        "properties": {},
                        "required": []
                    }
                }
            }
            
            # Ajouter les paramètres si disponibles
            if hasattr(tool, 'inputSchema') and tool.inputSchema:
                if isinstance(tool.inputSchema, dict):
                    if 'properties' in tool.inputSchema:
                        openai_tool["function"]["parameters"]["properties"] = tool.inputSchema['properties']
                    if 'required' in tool.inputSchema:
                        openai_tool["function"]["parameters"]["required"] = tool.inputSchema['required']
            
            openai_tools.append(openai_tool)
        
        return openai_tools
    
    async def call_tool(self, tool_name, arguments):
        """Appeler un outil MCP"""
        try:
            result = await self.session.call_tool(tool_name, arguments)
            if result.content:
                return result.content[0].text if hasattr(result.content[0], 'text') else str(result.content[0])
            return "Outil exécuté avec succès, aucun résultat retourné"
        except Exception as e:
            return f"Erreur lors de l'exécution de l'outil {tool_name}: {str(e)}"
    
    async def run(self, user_input):
        """Traiter une requête utilisateur"""
        tools_formatted = self.format_tools_for_openai()
        
        messages = [
            {"role": "system", "content": self.system_message},
            {"role": "user", "content": user_input}
        ]
        
        try:
            # Première requête au LLM
            response = self.client.chat.completions.create(
                model="deepseek-chat",
                messages=messages,
                tools=tools_formatted if tools_formatted else None,
                tool_choice="auto" if tools_formatted else None,
                temperature=0.7,
                max_tokens=2000
            )
            
            message = response.choices[0].message
            
            # Vérifier si le LLM veut utiliser des outils
            if hasattr(message, 'tool_calls') and message.tool_calls:
                # Ajouter la réponse du LLM aux messages
                messages.append({
                    "role": "assistant",
                    "content": message.content,
                    "tool_calls": message.tool_calls
                })
                
                # Exécuter chaque outil demandé
                for tool_call in message.tool_calls:
                    tool_name = tool_call.function.name
                    try:
                        arguments = json.loads(tool_call.function.arguments)
                    except json.JSONDecodeError:
                        arguments = {}
                    
                    print(f"🔧 Exécution de l'outil: {tool_name}")
                    print(f"📋 Arguments: {arguments}")
                    
                    # Appeler l'outil MCP
                    tool_result = await self.call_tool(tool_name, arguments)
                    
                    # Ajouter le résultat aux messages
                    messages.append({
                        "role": "tool",
                        "content": str(tool_result),
                        "tool_call_id": tool_call.id
                    })
                
                # Deuxième requête avec les résultats des outils
                final_response = self.client.chat.completions.create(
                    model="deepseek-chat",
                    messages=messages,
                    temperature=0.7,
                    max_tokens=1500
                )
                
                return final_response.choices[0].message.content
            else:
                return message.content
                
        except Exception as e:
            return f"Erreur lors du traitement: {str(e)}"

async def main():
    print("🚀 Démarrage du client MCP avec agent DeepSeek")
    
    # Vérifier les variables d'environnement
    deepseek_key = os.getenv("DEEPSEEK_API_KEY")
    if not deepseek_key:
        print("❌ DEEPSEEK_API_KEY non trouvée dans les variables d'environnement")
        print("💡 Vérifiez votre fichier .env ou ajoutez la variable:")
        print("   DEEPSEEK_API_KEY=votre_clé_api")
        return
    
    print(f"✅ DEEPSEEK_API_KEY trouvée: {deepseek_key[:10]}...{deepseek_key[-4:]}")
    
    # 1. Configurer l'agent LLM (DeepSeek)
    client = OpenAI(
        api_key=deepseek_key,
        base_url="https://openrouter.ai/api/v1",
    )
    
    # 2. Lancer le serveur MCP localement via stdio
    server_params = StdioServerParameters(
        command="python",
        args=["server.py"],
    )
    
    try:
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                print("✅ Connexion au serveur MCP établie")
                
                # Initialisation MCP
                await session.initialize()
                print("✅ Session MCP initialisée")
                
                # 3. Lister les outils disponibles
                tools_result = await session.list_tools()
                print("🛠️  Outils disponibles :")
                for tool in tools_result.tools:
                    print(f"  - {tool.name}: {tool.description}")
                
                if not tools_result.tools:
                    print("⚠️  Aucun outil trouvé sur le serveur MCP")
                
                # 4. Configurer l'agent avec les outils MCP
                agent = MCPAgent(client=client, session=session)
                agent.set_tools(tools_result.tools)
                
                print("\n" + "="*50)
                print("💬 Agent DevOps prêt ! Tapez 'exit' ou 'quit' pour quitter")
                print("="*50)
                
                # Exemples de commandes
                print("\n📚 Exemples de commandes:")
                print("1. 'Vérifie le statut du job 12345 pour le repo owner/repo'")
                print("2. 'Récupère les logs du dernier job qui a échoué'")
                print("3. 'Aide-moi à diagnostiquer une erreur de build'")
                print("4. 'Quelles sont les meilleures pratiques CI/CD?'")
                
                # 5. Lancer la boucle utilisateur ↔️ agent
                while True:
                    try:
                        prompt = input("\n🙋 Utilisateur > ").strip()
                        
                        if prompt.lower() in {"exit", "quit", "q"}:
                            print("👋 Au revoir !")
                            break
                        
                        if not prompt:
                            continue
                        
                        print("🤖 Agent en cours de traitement...")
                        response = await agent.run(prompt)
                        print(f"🤖 Agent > {response}")
                        
                    except KeyboardInterrupt:
                        print("\n👋 Arrêt demandé par l'utilisateur")
                        break
                    except Exception as e:
                        print(f"❌ Erreur: {e}")
    
    except FileNotFoundError:
        print("❌ Impossible de trouver le fichier server.py")
        print("💡 Assurez-vous que server.py existe dans le répertoire courant")
    except Exception as e:
        print(f"❌ Erreur de connexion au serveur MCP: {e}")
        print("💡 Vérifiez que votre serveur MCP est correctement configuré")

# Fonction de test pour vérifier la configuration
async def test_configuration():
    """Tester la configuration sans lancer l'agent complet"""
    print("🧪 Test de configuration...")
    
    # Test de la clé API
    deepseek_key = os.getenv("DEEPSEEK_API_KEY")
    if not deepseek_key:
        print("❌ DEEPSEEK_API_KEY manquante")
        return False
    
    print(f"✅ DEEPSEEK_API_KEY trouvée: {deepseek_key[:10]}...{deepseek_key[-4:]}")
    
    # Test de la connexion DeepSeek
    try:
        client = OpenAI(
            api_key=deepseek_key,
            base_url="https://openrouter.ai/api/v1",
        )
        
        # Test simple
        print("🔄 Test de connexion à DeepSeek...")
        response = client.chat.completions.create(
            model="deepseek/deepseek-chat-v3-0324:free",
            messages=[{"role": "user", "content": "Hello, test connection"}],
            max_tokens=50
        )
        print("✅ Connexion DeepSeek OK")
        print(f"📝 Réponse test: {response.choices[0].message.content}")
        
    except Exception as e:
        print(f"❌ Erreur DeepSeek: {e}")
        return False
    
    # Test du serveur MCP
    if not os.path.exists("server.py"):
        print("❌ server.py non trouvé dans le répertoire courant")
        print(f"📂 Répertoire actuel: {os.getcwd()}")
        return False
    
    print("✅ server.py trouvé")
    print("✅ Configuration semble correcte")
    return True

if __name__ == "__main__":
    print("Choisissez une option:")
    print("1. Lancer l'agent complet")
    print("2. Tester la configuration")
    
    choice = input("Votre choix (1 ou 2): ").strip()
    
    if choice == "2":
        asyncio.run(test_configuration())
    else:
        asyncio.run(main())