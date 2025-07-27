#!/usr/bin/env python3
"""
Script de test MCP corrigé - évite les erreurs de gestion des contextes
"""

import asyncio
import subprocess
import sys
import os
from dotenv import load_dotenv

async def test_mcp_connection_fixed(server_path: str):
    """Teste la connexion MCP avec gestion propre des ressources"""
    print("\n🔗 Test de connexion MCP (version corrigée)...")
    
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        
        # Configuration des paramètres serveur
        server_params = StdioServerParameters(
            command="python",
            args=["-m", "server.server"],
            env=None
        )
        print("1️⃣ Paramètres serveur configurés")
        
        # Utilisation directe sans AsyncExitStack pour éviter les conflits
        stdio_ctx = stdio_client(server_params)
        
        try:
            # Entrée dans le contexte stdio
            read_stream, write_stream = await asyncio.wait_for(
                stdio_ctx.__aenter__(), timeout=10
            )
            print("2️⃣ Transport stdio établi")
            
            # Création de la session
            session_ctx = ClientSession(read_stream, write_stream)
            
            try:
                # Entrée dans le contexte session
                session = await asyncio.wait_for(
                    session_ctx.__aenter__(), timeout=10
                )
                print("3️⃣ Session client créée")
                
                # Initialisation
                await asyncio.wait_for(session.initialize(), timeout=10)
                print("4️⃣ Session initialisée")
                
                # Test des outils
                response = await asyncio.wait_for(session.list_tools(), timeout=10)
                tools = [t.name for t in response.tools]
                print(f"5️⃣ Outils MCP disponibles ({len(tools)}): {tools}")
                
                # Test d'un outil si disponible
                if tools:
                    print(f"6️⃣ Test de l'outil: {tools[0]}")
                    try:
                        # Exemple d'appel (adaptez selon vos outils)
                        # result = await session.call_tool(tools[0], {})
                        # print(f"   Résultat: {result}")
                        print("   (Test d'appel désactivé - structure dépendante de l'outil)")
                    except Exception as e:
                        print(f"   ⚠️ Erreur d'appel: {e}")
                
                print("✅ Test de connexion MCP réussi!")
                return True
                
            finally:
                # Sortie propre du contexte session
                try:
                    await asyncio.wait_for(
                        session_ctx.__aexit__(None, None, None), timeout=5
                    )
                except Exception as e:
                    print(f"⚠️ Avertissement fermeture session: {e}")
                    
        finally:
            # Sortie propre du contexte stdio
            try:
                await asyncio.wait_for(
                    stdio_ctx.__aexit__(None, None, None), timeout=5
                )
            except Exception as e:
                print(f"⚠️ Avertissement fermeture stdio: {e}")
        
    except ImportError as e:
        print(f"❌ Erreur d'import MCP: {e}")
        return False
    except asyncio.TimeoutError:
        print("❌ Timeout lors de la connexion MCP")
        return False
    except Exception as e:
        print(f"❌ Erreur MCP: {type(e).__name__}: {e}")
        return False

async def quick_mcp_test():
    """Test rapide de fonctionnement MCP"""
    print("\n⚡ Test rapide MCP...")
    
    # Vérification des imports
    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        print("✅ Imports MCP OK")
    except ImportError as e:
        print(f"❌ Import MCP échoué: {e}")
        return False
    
    # Test de connexion basique
    return await test_mcp_connection_fixed("server/server.py")

def check_server_structure(server_path: str):
    """Vérifie la structure du serveur MCP"""
    print(f"\n📋 Vérification structure: {server_path}")
    
    if not os.path.exists(server_path):
        print(f"❌ Fichier serveur introuvable: {server_path}")
        return False
    
    try:
        with open(server_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        checks = [
            ('FastMCP import', 'from mcp.server.fastmcp import FastMCP' in content),
            ('FastMCP instance', 'FastMCP(' in content),
            ('Point d\'entrée', 'if __name__ == "__main__"' in content),
            ('Démarrage serveur', 'app.run()' in content or 'asyncio.run(' in content),
            ('Outils définis', '@app.tool' in content or 'mcp.add_tool' in content or '.add_tool' in content)
        ]
        
        all_ok = True
        for check_name, result in checks:
            status = "✅" if result else "❌"
            print(f"   {status} {check_name}")
            if not result:
                all_ok = False
        
        return all_ok
        
    except Exception as e:
        print(f"❌ Erreur lecture fichier: {e}")
        return False

async def main():
    """Fonction principale de test"""
    
    print("🧪 TEST MCP SIMPLIFIÉ")
    print("=" * 40)
    
    # Vérification environnement
    load_dotenv()
    
    # Test de la structure du serveur
    server_path = "server/server.py"
    if not check_server_structure(server_path):
        print("\n💡 Vérifiez la structure de votre serveur MCP")
        return
    
    # Test MCP
    if await quick_mcp_test():
        print("\n🎉 Tous les tests MCP sont passés! ✅")
        print("\n💡 Votre serveur MCP est prêt à être utilisé avec le client LLM")
    else:
        print("\n❌ Des problèmes ont été détectés")
        print("\n💡 Vérifications suggérées:")
        print("   - Le serveur démarre-t-il correctement?")
        print("   - Les dépendances MCP sont-elles installées?")
        print("   - Le chemin vers le serveur est-il correct?")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 Test interrompu")
    except Exception as e:
        print(f"\n💥 Erreur: {e}")