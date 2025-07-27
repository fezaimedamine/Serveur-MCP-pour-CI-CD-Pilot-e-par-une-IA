#!/usr/bin/env python3
"""
Script de diagnostic pour identifier les problèmes MCP
"""
import asyncio
import subprocess
import sys
import os
import json
import traceback
from pathlib import Path

async def test_server_startup(server_path: str):
    """Test si le serveur démarre correctement"""
    print(f"🧪 Test de démarrage du serveur: {server_path}")
    
    if not os.path.exists(server_path):
        print(f"❌ Le fichier serveur n'existe pas: {server_path}")
        return False
    
    try:
        # Test basic Python syntax
        result = subprocess.run([
            sys.executable, "-m", "py_compile", server_path
        ], capture_output=True, text=True, timeout=10)
        
        if result.returncode != 0:
            print(f"❌ Erreur de syntaxe Python dans {server_path}:")
            print(result.stderr)
            return False
        else:
            print("✅ Syntaxe Python valide")
    
    except Exception as e:
        print(f"❌ Erreur lors du test de syntaxe: {e}")
        return False
    
    # Test server execution
    try:
        print("🚀 Test d'exécution du serveur (5s max)...")
        process = subprocess.Popen([
            sys.executable, server_path
        ], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        
        try:
            stdout, stderr = process.communicate(timeout=5)
            print(f"❌ Le serveur s'est arrêté prématurément")
            print(f"   STDOUT: {stdout}")
            print(f"   STDERR: {stderr}")
            print(f"   Code de retour: {process.returncode}")
            return False
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
            print("✅ Le serveur reste actif (comportement attendu)")
            return True
            
    except Exception as e:
        print(f"❌ Erreur lors du test d'exécution: {e}")
        return False

async def test_mcp_imports():
    """Test des imports MCP"""
    print("\n📦 Test des dépendances MCP...")
    
    required_modules = [
        'mcp',
        'mcp.server',
        'mcp.server.fastmcp',
        'mcp.types'
    ]
    
    all_good = True
    for module in required_modules:
        try:
            __import__(module)
            print(f"✅ {module}")
        except ImportError as e:
            print(f"❌ {module}: {e}")
            all_good = False
    
    return all_good

def analyze_server_code(server_path: str):
    """Analyse le code du serveur pour des problèmes courants"""
    print(f"\n🔍 Analyse du code serveur: {server_path}")
    
    try:
        with open(server_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        issues = []
        
        # Check for common issues
        if 'if __name__ == "__main__"' not in content:
            issues.append("❌ Manque le bloc 'if __name__ == \"__main__\"'")
        
        if 'app.run()' not in content and 'asyncio.run(' not in content:
            issues.append("❌ Aucun appel à app.run() ou asyncio.run() trouvé")
        
        if 'FastMCP' in content:
            if 'app = FastMCP(' not in content:
                issues.append("❌ FastMCP importé mais pas instancié")
        
        if '@app.tool' not in content and 'def ' not in content:
            issues.append("⚠️  Aucun outil défini dans le serveur")
        
        if not issues:
            print("✅ Structure du serveur semble correcte")
        else:
            for issue in issues:
                print(f"   {issue}")
        
        return len(issues) == 0
        
    except Exception as e:
        print(f"❌ Erreur lors de l'analyse: {e}")
        return False

async def test_mcp_connection_detailed(server_path: str):
    """Test détaillé de la connexion MCP"""
    print(f"\n🔗 Test de connexion MCP détaillé...")
    
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client 
        
        from contextlib import AsyncExitStack
        
        exit_stack = AsyncExitStack()
        
        # Setup server parameters
        server_params = StdioServerParameters(
            command="python",
            args=[server_path],
            env=None
        )
        
        print("1️⃣ Création des paramètres serveur... ✅")
        
        # Connect to server with detailed logging
        print("2️⃣ Connexion au transport stdio...")
        try:
            stdio_transport = await asyncio.wait_for(
                exit_stack.enter_async_context(stdio_client(server_params)),
                timeout=10.0
            )
            stdio, write = stdio_transport
            print("   ✅ Transport stdio établi")
        except asyncio.TimeoutError:
            print("   ❌ Timeout lors de la connexion stdio (10s)")
            return False
        except Exception as e:
            print(f"   ❌ Erreur stdio: {type(e).__name__}: {e}")
            traceback.print_exc()
            return False
        
        print("3️⃣ Création de la session client...")
        try:
            session = await asyncio.wait_for(
                exit_stack.enter_async_context(ClientSession(stdio, write)),
                timeout=10.0
            )
            print("   ✅ Session créée")
        except asyncio.TimeoutError:
            print("   ❌ Timeout lors de la création de session (10s)")
            return False
        except Exception as e:
            print(f"   ❌ Erreur session: {type(e).__name__}: {e}")
            traceback.print_exc()
            return False
        
        print("4️⃣ Initialisation de la session...")
        try:
            await asyncio.wait_for(session.initialize(), timeout=10.0)
            print("   ✅ Session initialisée")
        except asyncio.TimeoutError:
            print("   ❌ Timeout lors de l'initialisation (10s)")
            return False
        except Exception as e:
            print(f"   ❌ Erreur initialisation: {type(e).__name__}: {e}")
            traceback.print_exc()
            return False
        
        print("5️⃣ Test de liste des outils...")
        try:
            response = await asyncio.wait_for(session.list_tools(), timeout=10.0)
            tools = response.tools
            print(f"   ✅ {len(tools)} outils trouvés: {[t.name for t in tools]}")
            return True
        except asyncio.TimeoutError:
            print("   ❌ Timeout lors de la liste des outils (10s)")
            return False
        except Exception as e:
            print(f"   ❌ Erreur outils: {type(e).__name__}: {e}")
            traceback.print_exc()
            return False
            
    except ImportError as e:
        print(f"❌ Import MCP échoué: {e}")
        return False
    except Exception as e:
        print(f"❌ Erreur inattendue: {type(e).__name__}: {e}")
        traceback.print_exc()
        return False
    finally:
        try:
            await exit_stack.aclose()
        except:
            pass

def check_environment():
    """Vérifie l'environnement"""
    print("🌍 Vérification de l'environnement...")
    
    print(f"   Python: {sys.version}")
    print(f"   Plateforme: {sys.platform}")
    print(f"   Répertoire actuel: {os.getcwd()}")
    
    # Check for .env file
    if os.path.exists('.env'):
        print("   ✅ Fichier .env trouvé")
    else:
        print("   ⚠️  Pas de fichier .env")
    
    # Check API keys
    from dotenv import load_dotenv
    load_dotenv()
    
    api_keys = ['OPENAI_API_KEY', 'DEEPSEEK_API_KEY']
    for key in api_keys:
        if os.getenv(key):
            print(f"   ✅ {key} configurée")
        else:
            print(f"   ❌ {key} manquante")

async def main():
    if len(sys.argv) < 2:
        print("❗ Usage: python diagnostic.py <chemin_serveur.py>")
        sys.exit(1)
    
    server_path = sys.argv[1]
    
    print("🔍 DIAGNOSTIC MCP")
    print("=" * 50)
    
    # Environment check
    check_environment()
    
    # MCP imports check
    if not await test_mcp_imports():
        print("\n💡 Installez MCP avec: pip install mcp")
        return
    
    # Server analysis
    if not analyze_server_code(server_path):
        print("\n💡 Vérifiez la structure de votre serveur")
    
    # Server startup test
    if not await test_server_startup(server_path):
        print("\n💡 Votre serveur a des problèmes de démarrage")
        return
    
    # Detailed MCP connection test
    success = await test_mcp_connection_detailed(server_path)
    
    if success:
        print("\n🎉 Diagnostic réussi ! Le serveur MCP fonctionne correctement.")
    else:
        print("\n❌ Des problèmes ont été détectés dans la connexion MCP.")
        print("\n💡 Suggestions:")
        print("   1. Vérifiez les logs d'erreur ci-dessus")
        print("   2. Assurez-vous que le serveur implémente correctement le protocole MCP")
        print("   3. Testez avec un serveur MCP exemple")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 Diagnostic interrompu")
    except Exception as e:
        print(f"\n💥 Erreur critique dans le diagnostic: {e}")
        traceback.print_exc()