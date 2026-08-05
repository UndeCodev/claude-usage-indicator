import { Extension } from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import St from 'gi://St';
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import Clutter from 'gi://Clutter';

function formatTokens(num) {
    if (!num || num <= 0) return '0';
    if (num >= 1_000_000_000) return (num / 1_000_000_000).toFixed(1) + 'B';
    if (num >= 1_000_000) return (num / 1_000_000).toFixed(1) + 'M';
    if (num >= 1_000) return (num / 1_000).toFixed(1) + 'k';
    return num.toString();
}

function formatCurrency(val, symbol = '$') {
    if (val === undefined || val === null) return `${symbol}0.00`;
    return `${symbol}${val.toFixed(2)}`;
}

export default class ClaudeUsageIndicatorExtension extends Extension {
    enable() {
        this._settings = this.getSettings('org.gnome.shell.extensions.claude-usage-indicator');

        // Create Panel Button
        this._indicator = new PanelMenu.Button(0.0, 'Claude Usage Indicator', false);
        this._indicator.add_style_class_name('claude-panel-button');

        const box = new St.BoxLayout({
            style_class: 'panel-status-menu-box',
            vertical: false,
            x_align: Clutter.ActorAlign.CENTER,
            y_align: Clutter.ActorAlign.CENTER,
        });

        this._iconLabel = new St.Label({
            text: '⚡',
            y_align: Clutter.ActorAlign.CENTER,
            style_class: 'claude-status-ok',
        });
        box.add_child(this._iconLabel);

        this._buttonText = new St.Label({
            text: 'Claude: ...',
            y_align: Clutter.ActorAlign.CENTER,
        });
        box.add_child(this._buttonText);

        this._indicator.add_child(box);
        Main.panel.addToStatusArea('claude-usage-indicator', this._indicator, 1, 'right');

        // Build Popup Menu UI
        this._buildMenu();

        // Start Auto Refresh Timer
        this._startTimer();

        // Initial Update
        this._updateData();
    }

    disable() {
        if (this._timeoutId) {
            GLib.Source.remove(this._timeoutId);
            this._timeoutId = null;
        }

        if (this._indicator) {
            this._indicator.destroy();
            this._indicator = null;
        }
        
        this._settings = null;
    }

    _startTimer() {
        if (this._timeoutId) {
            GLib.Source.remove(this._timeoutId);
        }

        let interval = 10;
        if (this._settings) {
            interval = Math.max(5, this._settings.get_int('refresh-interval') || 10);
        }

        this._timeoutId = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, interval, () => {
            this._updateData();
            return GLib.SOURCE_CONTINUE;
        });
    }

    _buildMenu() {
        const menu = this._indicator.menu;

        this._contentBox = new St.BoxLayout({
            vertical: true,
            style_class: 'claude-menu-container',
        });

        // 1. CARD: SESIÓN ACTUAL (5h)
        this._sessionCard = new St.BoxLayout({
            vertical: true,
            style_class: 'claude-card claude-card-active',
        });
        
        const activeHeaderBox = new St.BoxLayout({ vertical: false, style_class: 'claude-row' });
        this._sessionTitle = new St.Label({
            text: '⚡ Sesión Actual (5h)',
            style_class: 'claude-value-bold',
            x_expand: true,
        });
        this._modelBadge = new St.Label({
            text: 'Claude',
            style_class: 'claude-model-badge',
        });
        activeHeaderBox.add_child(this._sessionTitle);
        activeHeaderBox.add_child(this._modelBadge);
        this._sessionCard.add_child(activeHeaderBox);

        this._sessionCostLabel = new St.Label({
            text: 'Costo: $0.00',
            style_class: 'claude-cost-hero',
        });
        this._sessionCard.add_child(this._sessionCostLabel);

        this._sessionStatsLabel = new St.Label({
            text: 'Tokens: 0 | Mensajes: 0',
            style_class: 'claude-label',
        });
        this._sessionCard.add_child(this._sessionStatsLabel);

        this._sessionProjectLabel = new St.Label({
            text: 'Proyecto: Ninguno',
            style_class: 'claude-subtext',
        });
        this._sessionCard.add_child(this._sessionProjectLabel);

        this._contentBox.add_child(this._sessionCard);

        // 2. CARD: CONSUMO SEMANAL
        const weeklyTitle = new St.Label({
            text: '📅 Consumo Semanal',
            style_class: 'claude-section-title',
        });
        this._contentBox.add_child(weeklyTitle);

        this._weeklyCard = new St.BoxLayout({
            vertical: true,
            style_class: 'claude-card',
        });

        this._weeklyCostLabel = new St.Label({
            text: 'Semanal: $0.00 / $250.00 (0%)',
            style_class: 'claude-label',
        });
        this._weeklyCard.add_child(this._weeklyCostLabel);

        this._weeklyBarBg = new St.BoxLayout({ style_class: 'claude-progress-bg' });
        this._weeklyBarFill = new St.BoxLayout({ style_class: 'claude-progress-fill-ok' });
        this._weeklyBarBg.add_child(this._weeklyBarFill);
        this._weeklyCard.add_child(this._weeklyBarBg);

        this._weeklySubLabel = new St.Label({
            text: 'Tokens: 0 | Mensajes: 0',
            style_class: 'claude-subtext',
            margin_top: 4,
        });
        this._weeklyCard.add_child(this._weeklySubLabel);

        this._contentBox.add_child(this._weeklyCard);

        // Add container to menu item
        const menuItem = new PopupMenu.PopupBaseMenuItem({
            reactive: false,
            can_focus: false,
        });
        menuItem.add_child(this._contentBox);
        menu.addMenuItem(menuItem);

        menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());

        // Footer Actions
        const refreshItem = new PopupMenu.PopupMenuItem('🔄 Actualizar Datos');
        refreshItem.connect('activate', () => {
            this._updateData();
        });
        menu.addMenuItem(refreshItem);

        const prefsItem = new PopupMenu.PopupMenuItem('⚙️ Preferencias...');
        prefsItem.connect('activate', () => {
            this.openPreferences();
        });
        menu.addMenuItem(prefsItem);
    }

    _updateData() {
        let weeklyBud = 250.0;
        if (this._settings) {
            weeklyBud = this._settings.get_double('weekly-budget') || 250.0;
        }

        const scriptPath = GLib.build_filenamev([this.path, 'claude_usage_parser.py']);
        const cmd = `python3 "${scriptPath}" ${weeklyBud}`;

        try {
            GLib.spawn_command_line_async(cmd);
        } catch (e) {
            logError(e, 'Failed to spawn claude_usage_parser.py');
        }

        // Read summary JSON file
        const summaryPath = GLib.build_filenamev([GLib.get_home_dir(), '.claude', 'usage_summary.json']);
        const file = Gio.File.new_for_path(summaryPath);

        if (!file.query_exists(null)) return;

        file.load_contents_async(null, (obj, res) => {
            try {
                const [success, contents] = obj.load_contents_finish(res);
                if (!success) return;

                const text = new TextDecoder('utf-8').decode(contents);
                const data = JSON.parse(text);
                this._renderUI(data);
            } catch (e) {
                // Ignore transient read errors
            }
        });
    }

    _renderUI(data) {
        if (!data) return;

        const sym = (this._settings ? this._settings.get_string('currency-symbol') : '$') || '$';
        const fmt = (this._settings ? this._settings.get_string('panel-format') : 'compact') || 'compact';

        const s5 = data.session_5h || {};
        const w = data.weekly || {};
        const status = data.status || 'ok';

        // 1. Icon status indicator
        if (status === 'exceeded') {
            this._iconLabel.style_class = 'claude-status-exceeded';
            this._iconLabel.text = '⚠️';
        } else if (status === 'warning') {
            this._iconLabel.style_class = 'claude-status-warning';
            this._iconLabel.text = '⚡';
        } else {
            this._iconLabel.style_class = 'claude-status-ok';
            this._iconLabel.text = '⚡';
        }

        // 2. Top Bar Button Label
        if (fmt === 'session') {
            this._buttonText.text = `5h: ${formatCurrency(s5.cost, sym)}`;
        } else if (fmt === 'weekly') {
            this._buttonText.text = `Semanal: ${formatCurrency(w.cost, sym)}`;
        } else {
            // Detailed default: Sesión (5h) | Semanal
            this._buttonText.text = `5h: ${formatCurrency(s5.cost, sym)} | Semanal: ${formatCurrency(w.cost, sym)}`;
        }

        // 3. Card: Sesión Actual (5h)
        if (s5.has_activity) {
            this._sessionTitle.text = `⚡ Sesión Actual (5h)`;
            this._modelBadge.text = s5.active_model || 'Claude';
            this._sessionCostLabel.text = formatCurrency(s5.cost, sym);
            this._sessionStatsLabel.text = `Tokens: ${formatTokens(s5.tokens)} | ${s5.messages || 0} msgs`;
            this._sessionProjectLabel.text = `Proyecto: ${s5.active_project || 'Global'}`;
        } else {
            this._sessionTitle.text = `⚡ Sesión (5h Inactiva)`;
            this._modelBadge.text = 'Claude';
            this._sessionCostLabel.text = `${sym}0.00`;
            this._sessionStatsLabel.text = 'Tokens: 0 | 0 msgs';
            this._sessionProjectLabel.text = 'Sin actividad en las últimas 5 horas';
        }

        // 4. Card: Consumo Semanal
        const wCost = w.cost || 0.0;
        const wLimit = w.budget_limit || 250.0;
        const wPct = w.budget_percent || 0.0;
        const boundedPct = Math.min(100, Math.round(wPct));

        this._weeklyCostLabel.text = `Semanal: ${formatCurrency(wCost, sym)} / ${formatCurrency(wLimit, sym)} (${wPct.toFixed(1)}%)`;
        this._weeklyBarFill.width = Math.max(4, Math.floor(boundedPct * 2.8));
        this._weeklyBarFill.style_class = boundedPct >= 100 ? 'claude-progress-fill-danger' : (boundedPct >= 80 ? 'claude-progress-fill-warn' : 'claude-progress-fill-ok');
        this._weeklySubLabel.text = `Tokens: ${formatTokens(w.tokens)} | ${w.messages || 0} msgs`;
    }
}
