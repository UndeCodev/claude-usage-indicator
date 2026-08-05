#!/usr/bin/env bash
set -e

UUID="claude-usage-indicator@undecode.com"
TARGET_DIR="$HOME/.local/share/gnome-shell/extensions/$UUID"
SCHEMA_DIR="$HOME/.local/share/glib-2.0/schemas"

echo "🚀 Instalando Claude Usage Monitor GNOME Extension..."

# 1. Compilar esquema local
glib-compile-schemas ./schemas

# 2. Crear directorios de destino
mkdir -p "$TARGET_DIR"
mkdir -p "$SCHEMA_DIR"

# 3. Copiar archivos de extensión
cp -rf metadata.json extension.js stylesheet.css prefs.js claude_usage_parser.py schemas "$TARGET_DIR/"
chmod +x "$TARGET_DIR/claude_usage_parser.py"

# 4. Copiar e instalar esquema GSettings global de usuario
cp -f schemas/org.gnome.shell.extensions.claude-usage-indicator.gschema.xml "$SCHEMA_DIR/"
glib-compile-schemas "$SCHEMA_DIR"

# 5. Generar reporte inicial de consumo
echo "📊 Generando primer escaneo de uso..."
"$TARGET_DIR/claude_usage_parser.py" 50 250 > /dev/null

# 6. Habilitar extensión en GNOME Shell
echo "🔌 Habilitando extensión en GNOME Shell..."
gnome-extensions enable "$UUID" || true

echo "✅ Instalación completada exitosamente."
echo "💡 Si no ves el widget inmediatamente en la barra superior, presiona Alt+F2, escribe 'r' y presiona Enter (o reinicia tu sesión de escritorio)."
