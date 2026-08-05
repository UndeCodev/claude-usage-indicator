import { ExtensionPreferences } from 'resource:///org/gnome/Shell/Extensions/js/extensions/prefs.js';
import Adw from 'gi://Adw';
import Gtk from 'gi://Gtk';
import Gio from 'gi://Gio';

export default class ClaudeUsageIndicatorPreferences extends ExtensionPreferences {
    fillPreferencesWindow(window) {
        const settings = this.getSettings('org.gnome.shell.extensions.claude-usage-indicator');

        const page = new Adw.PreferencesPage({
            title: 'General',
            icon_name: 'dialog-information-symbolic',
        });

        // 1. Budget Group
        const budgetGroup = new Adw.PreferencesGroup({
            title: 'Límites de Presupuesto',
            description: 'Configura tus umbrales de advertencia para el consumo en USD.',
        });

        const dailyRow = new Adw.SpinRow({
            title: 'Presupuesto Diario (USD)',
            subtitle: 'Límite diario recomendado de gasto',
            adjustment: new Gtk.Adjustment({
                lower: 1.0,
                upper: 5000.0,
                step_increment: 5.0,
                page_increment: 25.0,
                value: settings.get_double('daily-budget') || 50.0,
            }),
            digits: 2,
        });
        dailyRow.connect('changed', () => {
            settings.set_double('daily-budget', dailyRow.get_value());
        });
        budgetGroup.add(dailyRow);

        const weeklyRow = new Adw.SpinRow({
            title: 'Presupuesto Semanal (USD)',
            subtitle: 'Límite semanal recomendado de gasto',
            adjustment: new Gtk.Adjustment({
                lower: 5.0,
                upper: 25000.0,
                step_increment: 25.0,
                page_increment: 100.0,
                value: settings.get_double('weekly-budget') || 250.0,
            }),
            digits: 2,
        });
        weeklyRow.connect('changed', () => {
            settings.set_double('weekly-budget', weeklyRow.get_value());
        });
        budgetGroup.add(weeklyRow);

        page.add(budgetGroup);

        // 2. Display & Interval Group
        const displayGroup = new Adw.PreferencesGroup({
            title: 'Visualización e Intervalos',
        });

        const refreshRow = new Adw.SpinRow({
            title: 'Frecuencia de Refresco (segundos)',
            subtitle: 'Intervalo de tiempo entre escaneos de consumo',
            adjustment: new Gtk.Adjustment({
                lower: 5,
                upper: 300,
                step_increment: 5,
                page_increment: 15,
                value: settings.get_int('refresh-interval') || 10,
            }),
        });
        refreshRow.connect('changed', () => {
            settings.set_int('refresh-interval', Math.floor(refreshRow.get_value()));
        });
        displayGroup.add(refreshRow);

        const symbolRow = new Adw.EntryRow({
            title: 'Símbolo de Moneda',
            text: settings.get_string('currency-symbol') || '$',
        });
        symbolRow.connect('changed', () => {
            settings.set_string('currency-symbol', symbolRow.get_text() || '$');
        });
        displayGroup.add(symbolRow);

        page.add(displayGroup);
        window.add(page);
    }
}
