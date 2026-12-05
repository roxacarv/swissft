# CLAUDE.md

App desktop em Python chamado **Swissft** (antes "ronop") para edição simples de vídeo, imagem e PDF. Repositório: `roxacarv/swissft`; pasta local: `~/Documentos/swissft/swissft`. A interface é **CustomTkinter 6** e o trabalho pesado é feito chamando os binários **ffmpeg/ffprobe** (vídeo), **Pillow** (dividir imagem) e **PyMuPDF** (`fitz`, PDF). Todo o texto da interface é em **português do Brasil**: mantenha assim.

## Rodar

```bash
cd swissft
python3 -m venv venv && venv/bin/pip install -r requirements.txt   # só na primeira vez
venv/bin/python swissft.py
```

Com argumentos o `swissft.py` roda a CLI em vez de abrir a janela (`cli.py`, subcomandos argparse):

```bash
swissft split-image foto.png --mode grid --rows 2 --cols 3 --output-dir pedacos [--zip pedacos.zip]
```

No PATH do usuário: `~/.local/bin/swissft` (script que roda o `swissft.py` com o Python do venv) e `~/.local/bin/ronop`, um symlink para ele mantido como alias. Esses arquivos ficam fora do repositório; se mover a pasta do projeto, atualize o caminho dentro do `swissft`.

Precisa de `ffmpeg` e `ffprobe` no PATH (`sudo apt install ffmpeg`) e do Tk do sistema (`python3-tk`). O código usa `-display_rotation`, que exige **FFmpeg ≥ 6.0**. Não há testes automatizados nem linter configurado. Para validar, rode o app e use a ferramenta alterada; para checar a sintaxe: `venv/bin/python -m py_compile swissft.py cli.py config_manager.py core/*.py ui/*.py tabs/*.py`.

## Arquitetura

```
swissft.py          SwissftApp: janela, barra lateral, troca de páginas (tkraise), lista TOOLS
cli.py              CLI (hoje: split-image), chamada pelo swissft.py quando há argumentos
config_manager.py   ~/.swissft_config.json (tema + pasta inicial por aba; lê ~/.ronop_config.json se o novo não existir)
core/               sem Tkinter, pode rodar em threads
  ffmpeg.py         probe() -> MediaInfo, extract_frame() -> PIL.Image, FFmpegProcess (progresso + cancelar),
                    constantes H264_ARGS / EVEN_DIMENSIONS, mp4_audio_args()
  timeutil.py       format_time / parse_time (hh:mm:ss.mmm)
  image_splitter.py motor de dividir imagem (Pillow): compute_tile_geometry, generate_tiles, save_tile,
                    split_image(SplitParams) usado pela aba e pela CLI
ui/
  base_tab.py       BaseTab, AppContext, FileField, primary_button, section
  job_runner.py     JobRunner (barra de status no rodapé) + Job
  dialogs.py        info/warning/error/ask_yes_no via CTkMessagebox
  filepicker.py     seletor de arquivos nativo: xdg-desktop-portal (jeepney) -> zenity -> tkinter.filedialog
  thumb_grid.py     grade de miniaturas com seleção ordenada (PDF e Vídeo -> Imagens)
  reorder_window.py janela de reordenar/remover itens antes de exportar
tabs/               uma ferramenta por página (subclasses de BaseTab)
```

### Convenções importantes

- **Nova ferramenta:** crie uma subclasse de `BaseTab` em `tabs/`, defina `TAB_NAME`, `ICON` e `SUBTITLE`, implemente `load_file(path)` (é chamado pelo diálogo e pelo drag & drop) e adicione a classe em `TOOLS` no `swissft.py`. A pasta padrão aparece sozinha na aba Configurar.
- **`TAB_NAME` é chave de configuração** (`default_folders` no JSON do usuário). Renomear uma aba faz o usuário perder a pasta salva.
- **Nunca rode o ffmpeg na thread da interface.** Use `self.runner.run(título, work, on_success=...)`; dentro de `work(job)`, chame `job.ffmpeg(args, duration)`. `args` não inclui `ffmpeg -y` (o `FFmpegProcess` já adiciona) e **o último argumento tem de ser o arquivo de saída**: em erro ou cancelamento esse arquivo é apagado. Os callbacks rodam na thread da interface. Passar `duration` dá uma barra de progresso real; sem ela, a barra fica indeterminada.
- Capture em variáveis locais o que `work` precisa (ex.: `duration = self.info.duration`) antes de chamar `runner.run`: o usuário pode carregar outro arquivo enquanto o job roda.
- **Diálogos:** use `ui.dialogs`, não `tkinter.messagebox`.
- **Abrir/salvar arquivos:** use `ui.filepicker` (`open_file`, `open_files`, `save_file`, `choose_folder`), **nunca `tkinter.filedialog` direto**. Ele usa o seletor do sistema via xdg-desktop-portal (o mesmo dos outros apps, inclusive no Wayland), cai para `zenity` e por último para o Tk. O seletor roda numa thread enquanto a interface espera em `wait_variable`, então a janela não congela. Os seletores nativos não acrescentam a extensão: `save_file(defaultextension=...)` faz isso e confirma a sobrescrita nesse caso. Nas abas, prefira `self.browse()`, `self.ask_open_files()` e `self.ask_save_file(ext, filetypes, source=..., suffix=...)`, que sugerem um nome e recusam salvar por cima da entrada.
- **Drag & drop:** o `tkinterdnd2` injeta `drop_target_register`/`dnd_bind` em todo widget Tk. A `BaseTab` já se registra e faz o parse com `tk.splitlist`. Para receber vários arquivos, sobrescreva `on_files_dropped(paths)`.
- **Não use `self.grid` como atributo** em widgets (sobrescreve o método `grid()` do Tk). O mesmo vale para `pack`, `place`, `config` etc.
- Imagens em widgets CTk: use `ctk.CTkImage` e guarde a referência num atributo (senão o GC apaga a imagem). O `tk.Canvas` do crop usa `ImageTk.PhotoImage`.

### Dividir imagem (`core/image_splitter.py`)

Veio do projeto separado "Split Img Tool" (PyQt6), que continua em `~/Documentos/ai-tools/Local Tools/Split Img Tool` mas não é mais usado. Regras herdadas:

- A matemática dos cortes fica **só** em `core/image_splitter.py`, compartilhada pela aba e pela CLI. Mudança de comportamento entra ali, nunca duplicada na interface.
- Nomes dos arquivos: `tile_<linha>_<coluna>.<ext>` no modo `grid` e `tile<índice>.<ext>` nos outros modos.
- A sobreposição tem de ser menor que a largura e a altura do pedaço.
- O redimensionamento opcional acontece depois do corte e mantém a proporção: só largura ajusta a altura, só altura ajusta a largura, e as duas juntas encaixam o pedaço dentro da caixa.
- GIF animado: a prévia mostra o primeiro quadro, mas a saída em GIF mantém a animação (`AnimatedTile`).
- As mensagens de erro do motor estão em inglês (vêm do projeto original) e aparecem como estão na interface.

### Particularidades de vídeo

- O ffmpeg **auto-rotaciona** ao decodificar. `MediaInfo.width/height` já devolvem as dimensões exibidas (consideram `rotation`), e os filtros (`crop`, `transpose`) operam sobre a imagem já girada. `MediaInfo.rotation` segue a convenção do ffprobe: graus **anti-horários**.
- Rotação rápida (sem perda): `-display_rotation:v:0 N -i in -c copy`. `N` é **absoluto** e anti-horário, então some à rotação existente (`info.rotation - graus_horários`). Só em MP4/MOV/M4V e só para rotações (espelhar exige recodificar).
- Saídas H.264 usam `H264_ARGS` (yuv420p) e precisam de dimensões pares (`EVEN_DIMENSIONS`, ou arredonde como no crop).
- Para cortar trechos: `-ss` **antes** do `-i` e `-t <duração>` depois (`TrimmableTab.range_args`/`duration_args`).
- Áudio em MP4: `mp4_audio_args(info)` copia quando o codec é compatível e converte para AAC quando não é.

## Dependências

Fixadas em `requirements.txt` (`customtkinter`, `CTkMessagebox`, `jeepney`, `tkinterdnd2-universal`, `pillow`, `PyMuPDF`). O PyQt6 do projeto original **não** é dependência. O `venv/` fica dentro do repositório, mas está no `.gitignore`.
