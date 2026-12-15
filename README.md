# 🧰 Swissft

**Um canivete suíço para vídeo, imagem e PDF.** Edições rápidas, sem abrir um editor pesado: escolha a ferramenta na barra lateral, solte o arquivo e pronto.

---

## ✨ O que ele faz

| | Ferramenta | Para quê |
|---|---|---|
| 🔄 | **Converter Formatos** | Vídeos e GIFs entre MP4, WebM, GIF, AVI e OGG, ou extrair o áudio (MP3) |
| ✂️ | **Dividir Vídeo** | Recortar só o trecho que interessa |
| 🔗 | **Juntar Vídeos** | Emendar vários vídeos na ordem que você escolher |
| ↪️ | **Rotacionar Vídeo** | Girar ou espelhar com um clique, com prévia na hora |
| 🖼️ | **Redimensionar (Crop)** | Arrastar um retângulo e manter só aquela área do vídeo |
| 💬 | **Texto e Emojis** | Escrever texto, balões e emojis em cima do vídeo (fixos ou em letreiro), em qualquer trecho, com margens extras na tela |
| 🎞️ | **Vídeo → Imagens** | Extrair quadros, escolher os melhores e salvar como PNG |
| 🧩 | **Dividir Imagem** | Cortar uma imagem em pedaços (grade, tamanho fixo, faixas...). GIFs continuam animados |
| 📄 | **Dividir PDF** | Selecionar páginas, reordenar e exportar um PDF novo |
| ⚙️ | **Configurar** | Tema claro/escuro e pasta inicial de cada ferramenta |

---

## 🚀 Instalação

Você precisa de **Python 3**, **FFmpeg 6+** e do **Tk**. Escolha o seu sistema:

### 🐧 Linux (Debian, Ubuntu e derivados)

```bash
sudo apt install ffmpeg python3-tk python3-venv
```

Dentro da pasta do projeto:

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python swissft.py
```

### 🍎 macOS (Homebrew)

> ⚠️ Possivelmente funcional, não testado num sistema real.

```bash
brew install python python-tk ffmpeg
```

Dentro da pasta do projeto:

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
venv/bin/python swissft.py
```

### 🪟 Windows

> ⚠️ Possivelmente funcional, não testado num sistema real.

1. Instale o **Python 3** pelo [python.org](https://www.python.org/downloads/) e marque **"Add python.exe to PATH"** (o Tk já vem junto)
2. Instale o **FFmpeg** no PowerShell:

   ```powershell
   winget install Gyan.FFmpeg
   ```

3. Feche e abra o terminal de novo. Dentro da pasta do projeto:

   ```powershell
   python -m venv venv
   venv\Scripts\pip install -r requirements.txt
   venv\Scripts\python swissft.py
   ```

## ▶️ Como usar

Abra o app com o último comando da instalação do seu sistema e:

1. 👈 Escolha a ferramenta na barra lateral
2. 📂 Abra o arquivo pelo botão **ou arraste e solte** na janela
3. 🎛️ Ajuste as opções (a prévia mostra o resultado)
4. 💾 Salve. O progresso aparece no rodapé e dá para **cancelar** a qualquer momento

> 💡 Ele nunca salva por cima do arquivo original.

---

## ⌨️ Pelo terminal

Com argumentos, o Swissft roda sem abrir a janela. Hoje ele divide imagens:

```bash
# grade de 2 linhas x 3 colunas
venv/bin/python swissft.py split-image foto.png --mode grid --rows 2 --cols 3 --output-dir pedacos

# mesma coisa, já empacotada num .zip
venv/bin/python swissft.py split-image foto.png --mode grid --rows 2 --cols 3 --zip pedacos.zip
```

> 🪟 No Windows, troque `venv/bin/python` por `venv\Scripts\python`.

Modos: `grid`, `fixed`, `vertical`, `horizontal`, `custom`. Veja todas as opções com:

```bash
venv/bin/python swissft.py split-image --help
```

---

## 📜 Licença

GPL-3.0. Veja [LICENSE](LICENSE).
