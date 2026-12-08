import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { scanBarcode } from "@web/core/barcode/barcode_dialog";
import { isBarcodeScannerSupported } from "@web/core/barcode/barcode_video_scanner";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

function errorMessage(error) {
    return (error && error.data && error.data.message) || (error && error.message) || _t("Terjadi kesalahan.");
}

export class SecurityApp extends Component {
    static template = "bengkel_antrian.SecurityApp";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.scannerSupported = isBarcodeScannerSupported();
        this.state = useState({
            tab: "checkin",
            plate: "",
            isBooking: false,
            checkinResult: null,
            busy: false,
            list: [],
            filter: "",
            editingId: null,
            editPlate: "",
            editError: "",
            checkoutPlate: "",
            qrCode: "",
            checkoutResult: null,
            config: { idms_mode: "off", idms_available: false },
        });
        onWillStart(() => Promise.all([this.loadList(), this.loadConfig()]));
        const timer = setInterval(() => this.state.tab === "list" && this.loadList(), 5000);
        onWillUnmount(() => clearInterval(timer));
    }

    async loadConfig() {
        try {
            this.state.config = await this.orm.silent.call("antrian.queue", "security_config", []);
        } catch {
        }
    }

    get manualBooking() {
        return !this.state.config.idms_available;
    }

    setTab(tab) {
        this.state.tab = tab;
        if (tab === "checkin") {
            this.loadConfig();
        }
        if (tab === "list") {
            this.loadList();
        }
    }

    async loadList() {
        try {
            this.state.list = await this.orm.silent.call("antrian.queue", "security_today_list", []);
        } catch {
        }
    }

    get filteredList() {
        const q = this.state.filter.replace(/\s+/g, "").toUpperCase();
        if (!q) {
            return this.state.list;
        }
        return this.state.list.filter(
            (t) => t.license_plate.replace(/\s+/g, "").includes(q) || t.name.includes(q)
        );
    }

    async checkIn(ev) {
        ev.preventDefault();
        if (!this.state.plate.trim() || this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            const ticket = await this.orm.call("antrian.queue", "action_check_in", [
                this.state.plate,
                this.manualBooking && this.state.isBooking,
            ]);
            this.state.checkinResult = { ok: true, ticket };
            this.state.plate = "";
            this.state.isBooking = false;
            this.loadList();
        } catch (error) {
            this.state.checkinResult = { ok: false, message: errorMessage(error) };
        } finally {
            this.loadConfig();
            this.state.busy = false;
        }
    }

    startEdit(ticket) {
        this.state.editingId = ticket.id;
        this.state.editPlate = ticket.license_plate;
        this.state.editError = "";
    }
    cancelEdit() {
        this.state.editingId = null;
    }
    async saveEdit(ticket) {
        try {
            await this.orm.write("antrian.queue", [ticket.id], { license_plate: this.state.editPlate });
            this.state.editingId = null;
            await this.loadList();
        } catch (error) {
            this.state.editError = errorMessage(error);
        }
    }

    async checkoutByPlate(ev) {
        ev.preventDefault();
        if (!this.state.checkoutPlate.trim() || this.state.busy) {
            return;
        }
        await this._checkout("action_gate_out_by_plate", this.state.checkoutPlate);
        if (this.state.checkoutResult && this.state.checkoutResult.ok) {
            this.state.checkoutPlate = "";
        }
    }

    async checkoutByCode(ev) {
        ev.preventDefault();
        if (!this.state.qrCode.trim() || this.state.busy) {
            return;
        }
        await this._checkout("action_gate_out_by_token", this.state.qrCode);
        this.state.qrCode = "";
    }

    async scanQr() {
        let code;
        try {
            code = await scanBarcode(this.env);
        } catch (error) {
            this.state.checkoutResult = { ok: false, message: errorMessage(error) };
            return;
        }
        if (code) {
            await this._checkout("action_gate_out_by_token", code);
        }
    }

    async _checkout(method, value) {
        this.state.busy = true;
        try {
            this.state.checkoutResult = await this.orm.call("antrian.queue", method, [value]);
        } catch (error) {
            this.state.checkoutResult = { ok: false, message: errorMessage(error) };
        } finally {
            this.state.busy = false;
        }
    }

    stateBadge(ticket) {
        return (
            {
                waiting: "text-bg-secondary",
                called: "text-bg-info",
                absent: "text-bg-warning",
                in_progress: "text-bg-primary",
                finished: "text-bg-success",
                gate_out: "text-bg-dark",
            }[ticket.state] || "text-bg-danger"
        );
    }
}

registry.category("actions").add("bengkel_antrian.security_app", SecurityApp);
