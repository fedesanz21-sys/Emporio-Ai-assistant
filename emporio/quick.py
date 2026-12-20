"""Instant commands: simple things Emporio can do without asking the AI.

"Emporio, open Spotify", "next song", "turn it down", "cierra Discord", "space mode"...
These are matched here in a few milliseconds and done right away. Anything that
isn't clearly one of these simple commands goes to the AI as usual, so the worst
case is just the normal (slower) path, never a wrong action.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable

from .config import IS_MAC, settings


@dataclass
class Quick:
    tool: str  # the same tool name the AI would have used (for the screen label)
    args: dict[str, Any]
    reply_en: str
    reply_es: str
    run: Callable[[], str]
    # Slow actions (quitting an app) run while he talks; fast ones run first so a
    # failure ("nothing is playing") can be said instead of the usual reply.
    background: bool = False
    failed: Callable[[str], bool] = field(default=lambda out: False)

    def reply(self, spanish: bool) -> str:
        return self.reply_es if spanish else self.reply_en


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[^a-z0-9' ]+", " ", text)
    return " ".join(text.split())


_FILLERS = {
    "hey", "hei", "ey", "hi", "yo", "ok", "okay", "oye", "eh", "please", "pls", "plz", "now",
    "ahora", "bro", "man", "porfa", "rapido", "quickly", "just", "and", "y",
}
_LEADS = [
    "can you", "could you", "would you", "will you", "i want you to", "go ahead and",
    "puedes", "podrias", "quiero que", "por favor",
]


def _strip(text: str) -> str:
    """Remove his name, greetings and politeness, keep the command."""
    wake = [_norm(w) for w in settings.wake_words] + [_norm(settings.assistant_name)]
    words = []
    for w in _norm(text).split():
        bare = w.rstrip("'s")
        if w in wake or bare in wake or difflib.get_close_matches(bare, wake, n=1, cutoff=0.8):
            continue
        words.append(w)
    s = " ".join(words)
    s = re.sub(r"\bpor favor\b", " ", s)
    changed = True
    while changed:
        changed = False
        s = s.strip()
        for lead in _LEADS:
            if s.startswith(lead + " "):
                s = s[len(lead):]
                changed = True
        first, _, rest = s.partition(" ")
        if first in _FILLERS and rest:
            s, changed = rest, True
        last = s.rsplit(" ", 1)
        if len(last) == 2 and last[1] in _FILLERS:
            s, changed = last[0], True
    return s.strip()


# ------------------------------------------------------------------ media

_MEDIA = [
    (r"(next|skip)( (song|track|one|it|this( song)?|the song))?|siguiente( cancion| tema)?|"
     r"pasa (la |de )?cancion|salta( la| esta)? cancion|la siguiente|otra cancion",
     "next", "Next one.", "Siguiente."),
    (r"(previous|last|go back( a)?)( song| track)?|(la )?(cancion )?anterior|vuelve( a la)? (cancion )?anterior",
     "previous", "Going back.", "La anterior."),
    (r"pause( the| it)?( music| song)?|stop the music|pausa( la musica| la cancion)?|para la musica|pausala",
     "stop", "Paused.", "En pausa."),
    (r"(turn( it| the volume| the music)? up|volume up|louder|make it louder)( a bit| a little)?|"
     r"sube( el)?( volumen| la musica| el volumen)?( un poco)?|mas alto|mas volumen",
     "volume_up", "Turning it up.", "Subiendo."),
    (r"(turn( it| the volume| the music)? down|volume down|quieter|lower( it| the volume)?)( a bit| a little)?|"
     r"baja( el)?( volumen| la musica| el volumen)?( un poco)?|mas bajo|menos volumen",
     "volume_down", "Turning it down.", "Bajando."),
]
_RESUME = (r"(resume|unpause|continue)( the)?( music| song)?|play( the)? music again|"
           r"(reanuda|continua|quita la pausa)( la musica)?")


def _media(cmd: str) -> Quick | None:
    from . import pc_control as pc

    for pattern, action, en, es in _MEDIA:
        if re.fullmatch(pattern, cmd):
            return Quick(
                "media_control", {"action": action, "steps": 5}, en, es,
                run=lambda a=action: pc.media(a, 5),
                failed=lambda out: out.startswith("Nothing") or out.startswith("ERROR"),
            )
    if IS_MAC and re.fullmatch(_RESUME, cmd):
        from . import mac_control as mc

        return Quick(
            "media_control", {"action": "play"}, "Back on.", "Seguimos.",
            run=mc.resume,
            failed=lambda out: out.startswith("Nothing"),
        )
    return None


# ------------------------------------------------------------------ themes

_THEME_WORDS = {
    "gold": "gold", "golden": "gold", "dorado": "gold", "oro": "gold",
    "midnight": "midnight", "medianoche": "midnight", "dark": "midnight", "black": "midnight",
    "silver": "silver", "plata": "silver", "plateado": "silver", "plateada": "silver",
    "space": "space", "espacio": "space", "espacial": "space", "stars": "space", "estrellas": "space",
    "crimson": "crimson", "red": "crimson", "rojo": "crimson", "roja": "crimson", "carmesi": "crimson",
    "music": "music", "musica": "music", "spotify": "music", "song": "music", "cancion": "music",
}
# These words also mean "play music", so they only pick the theme with mode/theme/modo/tema said.
_THEME_NEEDS_MODE = {"music", "musica", "spotify", "song", "cancion"}
_THEME_NAMES = {
    "gold": ("Gold mode.", "Modo dorado."),
    "midnight": ("Midnight mode.", "Modo medianoche."),
    "silver": ("Silver mode.", "Modo plata."),
    "space": ("Space mode.", "Modo espacio."),
    "crimson": ("Crimson mode.", "Modo carmesí."),
    "music": ("Music mode.", "Modo música."),
}


def _theme(cmd: str) -> Quick | None:
    m = re.fullmatch(
        r"(?:(?:switch|change|go|set it|put it|turn it)(?: it)?(?: to| into)? |pon(?:me)? (?:el )?|cambia(?: a| al)? |activa (?:el )?)?"
        r"(?:the |el |la )?(?:(?:modo|tema) (?:de )?)?(\w+)(?: (?:mode|theme|look))?",
        cmd,
    )
    if not m or m.group(1) not in _THEME_WORDS:
        return None
    # A bare word ("space") only counts with mode/theme/modo/tema around it.
    if cmd == m.group(1):
        return None
    if m.group(1) in _THEME_NEEDS_MODE and not re.search(r"\b(?:mode|theme|look|modo|tema)\b", cmd):
        return None
    theme = _THEME_WORDS[m.group(1)]
    en, es = _THEME_NAMES[theme]

    def run() -> str:
        from . import bus

        bus.emit({"type": "theme", "theme": theme})
        return f"Theme set to {theme}."

    return Quick("set_theme", {"theme": theme}, en, es, run=run)


# ------------------------------------------------------------------ lyrics

_LYRICS_VIEWS = [
    ("both", r"(?:show |put |pon |muestra )?(?:the |la )?(?:cover|portada) (?:and|with|y|con) (?:the |la |las )?(?:lyrics|letras?)"
             r"|(?:show |put |pon |muestra )?(?:the |la |las )?(?:lyrics|letras?) (?:and|with|y|con) (?:the |la )?(?:cover|portada)"),
    ("cover", r"(?:hide|turn off|remove|no|quita|oculta|sin)(?: the| la| las)? (?:lyrics|letras?)|(?:lyrics|letras?) off"),
    ("lyrics", r"(?:show|put on|turn on|open|pon|ponme|muestra|ensena)(?: me)?(?: the| la| las)? (?:lyrics|letras?)"
               r"|(?:lyrics|letras?)(?: on)?|(?:lyrics|letras?) (?:mode|only)|(?:modo|solo) (?:la )?letras?"),
]
_LYRICS_REPLIES = {
    "lyrics": ("Lyrics up.", "Ahí va la letra."),
    "both": ("Cover and lyrics.", "Portada y letra."),
    "cover": ("Lyrics off.", "Sin letra."),
}


def _lyrics(cmd: str) -> Quick | None:
    """'show the lyrics', 'hide lyrics', 'cover and lyrics', 'pon la letra': the Music theme's views."""
    for view, pattern in _LYRICS_VIEWS:
        if re.fullmatch(pattern, cmd):
            break
    else:
        return None
    en, es = _LYRICS_REPLIES[view]

    def run() -> str:
        from . import bus

        bus.emit({"type": "theme", "theme": "music"})
        bus.emit({"type": "music_view", "view": view})
        return f"Music theme, {view} view."

    return Quick("lyrics", {"view": view}, en, es, run=run)


# ------------------------------------------------------------- screensaver

_SAVER = (r"(?:(?:put |turn on |start |open |go to |pon |ponme |activa |abre )(?:the |el |la )?)?"
          r"(?:screen ?saver|salvapantallas|protector de pantalla)(?: mode| modo)?(?: on)?"
          r"|(?:modo )(?:screen ?saver|salvapantallas|reposo)")


def _saver(cmd: str) -> Quick | None:
    """'screensaver', 'put the screensaver on', 'pon el salvapantallas': the Music theme's screensaver."""
    if not re.fullmatch(_SAVER, cmd):
        return None

    def run() -> str:
        from . import bus

        bus.emit({"type": "theme", "theme": "music"})
        bus.emit({"type": "music_saver", "on": True})
        return "Music screensaver on."

    return Quick("music_saver", {}, "Screensaver on.", "Salvapantallas puesto.", run=run)


# ------------------------------------------------------------------- apps

_NOT_APPS = {"music", "musica", "song", "cancion", "it", "that", "this", "eso", "esto",
             "everything", "todo", "the page", "the panel", "la pagina", "email", "my email",
             "mail", "correo", "my mail", "homework", "deberes"}


def _exact_app(name: str) -> str | None:
    """An installed app whose name matches what was said (no guessing)."""
    from . import mac_control as mc

    name = name.strip()
    if not name or name in _NOT_APPS or len(name) < 3:
        return None
    alias = mc._ALIASES.get(name)
    if alias and mc.is_installed(alias):
        return alias
    apps = mc.installed_apps()
    by_norm = {_norm(a): a for a in apps}
    if name in by_norm:
        return by_norm[name]
    starts = [a for n, a in by_norm.items() if n.startswith(name + " ") or n == name]
    if len(starts) == 1 and len(name) >= 4:
        return starts[0]
    return None


def _apps(cmd: str) -> Quick | None:
    if not IS_MAC:
        return None  # app names on Windows go through the AI
    from . import mac_control as mc

    m = re.fullmatch(r"(?:open|launch|start up|abre|abreme|abrir|inicia|ejecuta)(?: up)? (?:the |el |la |app |la app |la aplicacion )?(.+?)(?: app| aplicacion)?", cmd)
    if m:
        app = _exact_app(m.group(1))
        if app:
            return Quick("open_app", {"name": app}, f"Opening {app}.", f"Abriendo {app}.",
                         run=lambda: mc.open_app(app))
    m = re.fullmatch(r"(?:close|quit|exit|kill|cierra|cierrame|cerrar|sal de|quita)(?: the| el| la)? (.+?)(?: app| aplicacion)?", cmd)
    if m:
        app = _exact_app(m.group(1))
        if app and app.lower() not in mc._PROTECTED:
            return Quick("close_app", {"name": app}, f"Closing {app}.", f"Cerrando {app}.",
                         run=lambda: mc.close_app(app), background=True)
    return None


_MUSIC_ON = (r"(?:play|put on|turn on|start|throw on)(?: some| the| my)? (?:music|spotify|tunes)(?: on spotify)?|"
             r"(?:pon|ponme|enciende|abre y pon)(?: algo de| la| mi)? (?:musica|spotify)(?: en spotify)?")


def _music(cmd: str) -> Quick | None:
    if not re.fullmatch(_MUSIC_ON, cmd):
        return None
    from . import pc_control as pc

    return Quick("play_spotify", {"query": ""}, "Music coming up.", "Marchando la música.",
                 run=lambda: pc.spotify("", "any"), background=True)


_PLAY_SONG = (r"(?:play|put on|throw on|bump|pon|ponme|reproduce|toca)(?: me)?"
              r"(?: the song| the track| song| track| la cancion| el tema| la canción)? (.+?)"
              r"(?: on spotify| in spotify| en spotify| for me| please)?")
# Things that aren't a song: these go to the AI.
_NOT_SONGS = {
    "a game", "game", "games", "a video", "video", "videos", "youtube", "netflix", "a movie", "movie",
    "a joke", "chess", "trivia", "a round", "un juego", "juego", "una pelicula", "pelicula", "it",
    "that", "this", "eso", "esto", "something", "anything", "algo", "random", "a song", "songs",
    "some songs", "una cancion", "canciones", "the next one", "next", "it again", "again", "back",
    "otra", "otra cancion", "la siguiente", "la anterior", "la musica", "music", "musica",
}
_NOT_SONG_WORDS = {"game", "video", "youtube", "netflix", "movie", "joke", "juego", "pelicula", "chess",
                   "next", "previous", "siguiente", "anterior", "mode", "modo", "theme", "tema"}


def _song(cmd: str) -> Quick | None:
    """'play Passion Fruit by Drake', 'ponme Tusa en Spotify': find it and start it."""
    if not IS_MAC:
        return None  # on Windows the AI handles it
    m = re.fullmatch(_PLAY_SONG, cmd)
    if not m:
        return None
    what = re.sub(r"^(?:some|algo de|un poco de) ", "", m.group(1)).strip()
    if len(what) < 2 or what in _NOT_SONGS or _NOT_SONG_WORDS & set(what.split()):
        return None
    kind = "any"
    k = re.match(r"(?:the |my |el |la |mi )?(album|playlist|artist|disco|artista) (.+)", what)
    if k:
        kind = {"disco": "album", "artista": "artist"}.get(k.group(1), k.group(1))
        what = k.group(2)
    from . import pc_control as pc

    title = re.sub(r"\b(By|De|On|The|In|Of)\b", lambda m: m.group(1).lower(),
                   what.title() if what.islower() else what)
    title = title[:1].upper() + title[1:]
    return Quick(
        "play_spotify", {"query": what, "kind": kind}, f"Playing {title}.", f"Poniendo {title}.",
        run=lambda: pc.spotify(what, kind), background=True,
        failed=lambda out: not out.startswith("Playing"),
    )


_FOCUS = (
    r"(?:(?:go|switch|turn on|activate|enter|start|put on|put it in|time for|lets go|let's go)(?: to| into| in)? )?"
    r"(?:the |my )?(?:concentrate|concentration|concentrating|focus|lock in|lockin|locked in) mode(?: on)?|"
    r"(?:let's |lets |time to |its |it's )?lock in(?: time)?|"
    r"(?:es )?hora de (?:concentrarse|concentrarme|concentrarnos|lock in)|"
    r"(?:(?:activa|pon|ponme|entra en|enciende|modo)(?: el| en)? )?(?:el )?"
    r"modo (?:concentracion|concentrado|concentrarse|concentrar|enfoque|foco|lock in|lockin)"
)


def _focus(cmd: str) -> Quick | None:
    if not re.fullmatch(_FOCUS, cmd):
        return None
    from . import focus

    return Quick("concentrate_mode", {}, focus.REPLY_EN, focus.REPLY_ES,
                 run=focus.start, background=True, failed=focus.failed)


# ------------------------------------------------------------------ window

# "Emporio, come back": his window jumps back to the front, full screen.
_COME_BACK = (
    r"(?:come|get) (?:right )?back(?: here| to me| up)?(?: full screen| in full screen)?|"
    r"bring (?:yourself|emporio) back(?: up)?|"
    r"(?:go |switch |take me |bring me |get me )?back to(?: you| the app)?|"
    r"go to|switch to|switch back|open|show|show yourself|show up|pull (?:yourself )?up|"
    r"(?:go )?full ?screen|"
    r"(?:vuelve|regresa|ven)(?: aqui| aca| conmigo| a pantalla completa)?|pantalla completa|muestrate"
)
COME_BACK_PHRASE = "Emporio, come back"


def _window(cmd: str) -> Quick | None:
    if not re.fullmatch(_COME_BACK, cmd):
        return None
    from . import window

    return Quick("show_emporio", {}, "I'm back.", "Aquí estoy.", run=window.bring_back)


# ------------------------------------------------------------------ google

# "Emporio, connect my Gmail" / "conecta mi Classroom"
_CONNECT_GOOGLE = (
    r"(?:connect|link|hook up|sign in to|sign into|log in to|login to|log into|set up|setup|"
    r"reconnect|conecta|conectar|vincula|vincular|configura|configurar)"
    r"(?: me)?(?: (?:to|with|a|con|up))?(?: (?:my|mi|el|la))?"
    r" (?:gmail|google|email|mail|correo|classroom|google classroom|"
    r"gmail and classroom|gmail y classroom|gmail and google classroom)(?: account| cuenta)?"
)


# "Emporio, connect my school account": Classroom on a different Google account.
_CONNECT_SCHOOL = (
    r"(?:connect|link|hook up|sign in to|sign into|log in to|login to|log into|set up|setup|"
    r"reconnect|add|conecta|conectar|vincula|vincular|configura|configurar|anade|pon)"
    r"(?: me)?(?: (?:to|with|a|con|up))?(?: (?:my|mi|el|la))?"
    r" (?:school|school account|school email|school google|school classroom|school gmail|"
    r"classroom (?:with|on|from) my school (?:account|email)|"
    r"cuenta del? (?:cole|colegio|instituto|insti|escuela)|"
    r"correo del? (?:cole|colegio|instituto|insti|escuela))(?: account| cuenta)?"
)


def _google(cmd: str) -> Quick | None:
    school = bool(re.fullmatch(_CONNECT_SCHOOL, cmd))
    if not school and not re.fullmatch(_CONNECT_GOOGLE, cmd):
        return None
    from . import google_services as google

    # The result says what to do (sign in, or follow the setup window), so it's the reply.
    quick = Quick("connect_google", {"school": school}, "", "", run=lambda: "")

    def run() -> str:
        quick.reply_en = google.start_connect(school=school)
        quick.reply_es = google.connect_reply_es(quick.reply_en)
        return quick.reply_en

    quick.run = run
    return quick


# "Emporio, check my Classroom" / "Emporio, Classroom": read it in Chrome, fill the card.
_CHECK_CLASSROOM = (
    r"(?:(?:check|read|look at|look in|update|refresh|go through|scan|get|show me|"
    r"mira|revisa|comprueba|chequea|actualiza|lee|echa un vistazo a)"
    r"(?: (?:my|mi|el|la|on|en))?(?: google)? classroom|"
    r"(?:my |mi |google )?classroom|"
    r"what(?:'s| is) (?:on|in) (?:my )?classroom|anything (?:on|in) (?:my )?classroom|"
    r"(?:que|qué) hay (?:en|de) (?:mi )?classroom|"
    r"(?:check|mira|revisa) (?:my |mis )?(?:classroom )?(?:tasks|tareas|to ?do))"
)


def _check_classroom(cmd: str) -> Quick | None:
    if not re.fullmatch(_CHECK_CLASSROOM, cmd):
        return None
    from . import classroom_browser as cb

    return Quick("check_classroom", {}, "Checking Classroom.", "Miro Classroom.",
                 run=cb.check_and_report, background=True)


# "Emporio, show me my Gmail" / "Emporio, emails": the big Gmail view, instantly.
_SHOW_GMAIL = (
    r"(?:(?:show|open|pull up|bring up|let me see|see|ensename|muestrame|abre|abreme|pon)"
    r"(?: me)?(?: (?:my|mi|mis|el|la|los))? (?:gmail|emails?|e mails?|mails?|inbox|correos?|"
    r"bandeja de entrada)|(?:my |mis )?(?:gmail|emails|e mails|inbox|correos))"
)


def _gmail(cmd: str) -> Quick | None:
    if not re.fullmatch(_SHOW_GMAIL, cmd):
        return None

    def run() -> str:
        from . import bus

        bus.emit({"type": "open_gmail"})
        return "Here's your Gmail."

    return Quick("show_gmail", {}, "Here's your Gmail.", "Aquí tienes tu Gmail.", run=run)


def match(text: str) -> Quick | None:
    """The instant command in what was said, or None to let the AI handle it."""
    cmd = _strip(text)
    if not cmd or len(cmd.split()) > 7:
        return None
    for finder in (_window, _focus, _google, _check_classroom, _gmail, _media, _music, _theme, _lyrics, _saver, _song, _apps):
        try:
            found = finder(cmd)
        except Exception:
            found = None
        if found:
            return found
    return None


def common_lines() -> list[str]:
    """Every fixed reply above, to prepare the voice for them in advance."""
    lines = []
    for _, _, en, es in _MEDIA:
        lines += [en, es]
    for en, es in _THEME_NAMES.values():
        lines += [en, es]
    from . import focus

    lines += [focus.REPLY_EN, focus.REPLY_ES]
    lines += ["Checking Classroom.", "Miro Classroom.", "Here's your Gmail.", "Aquí tienes tu Gmail."]
    lines += ["I'm back.", "Aquí estoy.", "Back on.", "Seguimos.", "Music coming up.", "Marchando la música.",
              "No hay nada sonando ahora mismo."]
    return lines
