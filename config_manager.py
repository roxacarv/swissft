import copy
import json
import os


class ConfigManager:
    """Preferências do usuário em ~/.swissft_config.json.

    As chaves de "default_folders" são os TAB_NAME das abas (ex.: "Dividir Vídeo").
    """

    CONFIG_FILE = os.path.expanduser("~/.swissft_config.json")
    LEGACY_CONFIG_FILE = os.path.expanduser("~/.ronop_config.json")  # nome antigo do app
    DEFAULT_CONFIG = {"theme": "dark", "default_folders": {}}

    def __init__(self):
        self.config = self.load_config()

    def load_config(self):
        config = copy.deepcopy(self.DEFAULT_CONFIG)
        path = self.CONFIG_FILE
        if not os.path.exists(path) and os.path.exists(self.LEGACY_CONFIG_FILE):
            path = self.LEGACY_CONFIG_FILE  # migra: o próximo save grava no arquivo novo
        try:
            with open(path, encoding="utf-8") as f:
                stored = json.load(f)
        except (OSError, ValueError):
            return config
        if isinstance(stored, dict):
            config["theme"] = stored.get("theme", config["theme"])
            folders = stored.get("default_folders")
            if isinstance(folders, dict):
                config["default_folders"].update(folders)
        return config

    def save_config(self):
        tmp = self.CONFIG_FILE + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=4, ensure_ascii=False)
            os.replace(tmp, self.CONFIG_FILE)  # escrita atômica
        except OSError as e:
            print(f"Erro ao salvar configuração: {e}")

    def get_theme(self):
        return self.config.get("theme", "dark")

    def set_theme(self, theme):
        self.config["theme"] = theme
        self.save_config()

    def get_default_folder(self, tab_name):
        return self.config["default_folders"].get(tab_name, "")

    def set_default_folder(self, tab_name, folder_path, save=True):
        self.config["default_folders"][tab_name] = folder_path
        if save:
            self.save_config()
