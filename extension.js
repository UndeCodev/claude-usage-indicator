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

        // Build Popup Menu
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

        // Custom Main Box
        this._contentBox = new St.BoxLayout({
            vertical: true,
            style_class: 'claude-menu-container',
        });

        // 1. ACTIVE SESSION SECTION
        this._activeCard = new St.BoxLayout({
            vertical: true,
            style_class: 'claude-card claude-card-active',
        });
        
        const activeHeaderBox = new St.BoxLayout({ vertical: false, style_class: 'claude-row' });
        this._activeTitle = new St.Label({
            text: '🟢 Sesión Activa',
            style_class: 'claude-value-bold',
            x_expand: true,
        });
        this._modelBadge = new St.Label({
            text: 'Sonnet 3.5',
            style_class: 'claude-model-badge',
        });
        activeHeaderBox.add_child(this._activeTitle);
        activeHeaderBox.add_child(this._modelBadge);
        this._activeCard.add_child(activeHeaderBox);

        this._activeProjectLabel = new St.Label({
            text: 'Proyecto: Ninguno',
            style_class: 'claude-subtext',
        });
        this._activeCard.add_child(this._activeProjectLabel);

        this._activeStatsLabel = new St.Label({
            text: 'Tokens: 0 | Costo: $0.00',
            style_class: 'claude-label',
        });
        this._activeCard.add_child(this._activeStatsLabel);

        this._contentBox.add_child(this._activeCard);

        // 2. BUDGET & PERIODS SECTION
        const budgetTitle = new St.Label({
            text: 'Presupuesto y Consumo',
            style_class: 'claude-section-title',
        });
        this._contentBox.add_child(budgetTitle);

        this._budgetCard = new St.BoxLayout({
            vertical: true,
            style_class: 'claude-card',
        });

        // Today row
        this._todayLabel = new St.Label({
            text: 'Hoy: $0.00 / $50.00 (0%)',
            style_class: 'claude-label',
        });
        this._todayBarBg = new St.BoxLayout({ style_class: 'claude-progress-bg' });
        this._todayBarFill = new St.BoxLayout({ style_class: 'claude-progress-fill-ok' });
        this._todayBarBg.add_child(this._todayBarFill);

        this._budgetCard.add_child(this._todayLabel);
        this._budgetCard.add_child(this._todayBarBg);

        // Weekly row
        this._weeklyLabel = new St.Label({
            text: 'Esta Semana: $0.00 / $250.00 (0%)',
            style_class: 'claude-label',
            margin_top: 8,
        });
        this._weeklyBarBg = new St.BoxLayout({ style_class: 'claude-progress-bg' });
        this._weeklyBarFill = new St.BoxLayout({ style_class: 'claude-progress-fill-ok' });
        this._weeklyBarBg.add_child(this._weeklyBarFill);

        this._budgetCard.add_child(this._weeklyLabel);
        this._budgetCard.add_child(this._weeklyBarBg);

        this._contentBox.add_child(this._budgetCard);

        // 3. TOP PROJECTS SECTION
        const projTitle = new St.Label({
            text: 'Top Proyectos',
            style_class: 'claude-section-title',
        });
        this._contentBox.add_child(projTitle);

        this._projectsCard = new St.BoxLayout({
            vertical: true,
            style_class: 'claude-card',
        });
        this._projectsListLabel = new St.Label({
            text: 'Cargando proyectos...',
            style_class: 'claude-subtext',
        });
        this._projectsCard.add_child(this._projectsListLabel);
        this._contentBox.add_child(this._projectsCard);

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
        let dailyBud = 50.0;
        let weeklyBud = 250.0;
        if (this._settings) {
            dailyBud = this._settings.get_double('daily-budget') || 50.0;
            weeklyBud = this._settings.get_double('weekly-budget') || 250.0;
        }

        const scriptPath = GLib.build_filenamev([this.path, 'claude_usage_parser.py']);
        const cmd = `python3 "${scriptPath}" ${dailyBud} ${weeklyBud}`;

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
                // Ignore transient read errors while parser is writing
            }
        });
    }

    _renderUI(data) {
        if (!data) return;

        const sym = (this._settings ? this._settings.get_string('currency-symbol') : '$') || '$';
        const fmt = (this._settings ? this._settings.get_string('panel-format') : 'compact') || 'compact';

        // 1. Top Panel Text & Icon Status
        const b = data.budget || {};
        const warn = b.warning_level || 'ok';
        
        if (warn === 'exceeded') {
            this._iconLabel.style_class = 'claude-status-exceeded';
            this._iconLabel.text = '⚠️';
        } else if (warn === 'warning') {
            this._iconLabel.style_class = 'claude-status-warning';
            this._iconLabel.text = '⚡';
        } else {
            this._iconLabel.style_class = 'claude-status-ok';
            this._iconLabel.text = '⚡';
        }

        const act = data.active_session;
        const today = data.today || {};
        const weekly = data.weekly || {};

        if (fmt === 'session' && act) {
            this._buttonText.text = `Sesión: ${formatCurrency(act.cost, sym)}`;
        } else if (fmt === 'detailed') {
            this._buttonText.text = `Hoy: ${formatCurrency(today.cost, sym)} | Sem: ${formatCurrency(weekly.cost, sym)}`;
        } else {
            // Compact
            this._buttonText.text = `Claude: ${formatCurrency(today.cost, sym)}`;
        }

        // 2. Active Session Card
        if (act && act.active) {
            this._activeTitle.text = `🟢 Sesión Activa (${act.messages || 0} msgs)`;
            this._modelBadge.text = act.model || 'Claude';
            this._activeProjectLabel.text = `Proyecto: ${act.project || 'Global'}`;
            this._activeStatsLabel.text = `Tokens: ${formatTokens(act.tokens)} | Costo: ${formatCurrency(act.cost, sym)}`;
        } else if (act) {
            this._activeTitle.text = `⚪ Última Sesión`;
            this._modelBadge.text = act.model || 'Claude';
            this._activeProjectLabel.text = `Proyecto: ${act.project || 'Global'}`;
            this._activeStatsLabel.text = `Tokens: ${formatTokens(act.tokens)} | Costo: ${formatCurrency(act.cost, sym)}`;
        } else {
            this._activeTitle.text = `⚪ Sin Sesión Activa`;
            this._modelBadge.text = 'Claude';
            this._activeProjectLabel.text = 'Inicia Claude Code para ver la actividad';
            this._activeStatsLabel.text = 'Tokens: 0 | Costo: $0.00';
        }

        // 3. Today & Weekly Budget Progress
        const tCost = today.cost || 0.0;
        const dLimit = b.daily_limit || 50.0;
        const dPct = Math.min(100, Math.round((tCost / dLimit) * 100));

        this._todayLabel.text = `Hoy: ${formatCurrency(tCost, sym)} / ${formatCurrency(dLimit, sym)} (${dPct}%)`;
        this._todayBarFill.width = Math.max(4, Math.floor(dPct * 2.8));
        this._todayBarFill.style_class = dPct >= 100 ? 'claude-progress-fill-danger' : (dPct >= 80 ? 'claude-progress-fill-warn' : 'claude-progress-fill-ok');

        const wCost = weekly.cost || 0.0;
        const wLimit = b.weekly_limit || 250.0;
        const wPct = Math.min(100, Math.round((wCost / wLimit) * 100));

        this._weeklyLabel.text = `Esta Semana: ${formatCurrency(wCost, sym)} / ${formatCurrency(wLimit, sym)} (${wPct}%)`;
        this._weeklyBarFill.width = Math.max(4, Math.floor(wPct * 2.8));
        this._weeklyBarFill.style_class = wPct >= 100 ? 'claude-progress-fill-danger' : (wPct >= 80 ? 'claude-progress-fill-warn' : 'claude-progress-fill-ok');

        // 4. Top Projects List
        const projs = (data.projects || []).slice(0, 4);
        if (projs.length > 0) {
            let lines = [];
            projs.forEach((p, idx) => {
                lines.push(`${idx + 1}. ${p.name}: ${formatTokens(p.tokens)} tok (${formatCurrency(p.cost, sym)})`);
            });
            this._projectsListLabel.text = lines.join('\n');
        } else {
            this._projectsListLabel.text = 'Sin proyectos registrados';
        }
    }
}
