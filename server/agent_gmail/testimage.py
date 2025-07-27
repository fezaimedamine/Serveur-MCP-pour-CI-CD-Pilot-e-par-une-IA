import os
import matplotlib.pyplot as plt
import PIL.Image

# 1. Créer le dossier s'il n'existe pas
output_dir = "D:/fezaimohamedelamine/ia_genrative/mcp_ci_cd/server/assets"
os.makedirs(output_dir, exist_ok=True)

# 2. Générer une image simple
plt.plot([1, 2, 3], [4, 5, 6])
plt.title("Test Email Result")
plt.savefig(os.path.join(output_dir, "email_result.png"))
plt.close()

# 3. Afficher l’image
PIL.Image.open(os.path.join(output_dir, "email_result.png")).show()
