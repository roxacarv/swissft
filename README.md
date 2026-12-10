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
| 🎞️ | **Vídeo → Imagens** | Extrair quadros, escolher os melhores e salvar como PNG |
| 🧩 | **Dividir Imagem** | Cortar uma imagem em pedaços (grade, tamanho fixo, faixas...). GIFs continuam animados |
| 📄 | **Dividir PDF** | Selecionar páginas, reordenar e exportar um PDF novo |
| ⚙️ | **Configurar** | Tema claro/escuro e pasta inicial de cada ferramenta |

---

## 🚀 Instalação

Você precisa de **Python 3**, **FFmpeg 6+** e do **Tk**:

```bash
sudo apt install ffmpeg python3-tk python3-venv
```

Depois, dentro da pasta do projeto:

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

## ▶️ Como usar

```bash
venv/bin/python swissft.py
```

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

Modos: `grid`, `fixed`, `vertical`, `horizontal`, `custom`. Veja todas as opções com:

```bash
venv/bin/python swissft.py split-image --help
```

---

## 📜 Licença

GPL-3.0. Veja [LICENSE](LICENSE).
