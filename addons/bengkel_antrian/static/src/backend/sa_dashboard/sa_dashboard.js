/** @odoo-module **/

import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const REFRESH_MS = 3000;

export class SaDashboard extends Component {
    static template = "bengkel_antrian.SaDashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({ data: null, busy: false });
        onWillStart(() => this.load());
        const timer = setInterval(() => this.load(true), REFRESH_MS);
        onWillUnmount(() => clearInterval(timer));
    }

    async load(silent = false) {
        if (silent && this.state.busy) {
            return;
        }
        const orm = silent ? this.orm.silent : this.orm;
        try {
            this.state.data = await orm.call("antrian.queue", "sa_dashboard_data", []);
        } catch (e) {
            if (!silent) {
                throw e;
            }
        }
    }

    async run(method, ids, successMessage) {
        if (this.state.busy) {
            return;
        }
        this.state.busy = true;
        try {
            await this.orm.call("antrian.queue", method, ids ? [ids] : []);
            if (successMessage) {
                this.notification.add(successMessage, { type: "success" });
            }
        } finally {
            this.state.busy = false;
            await this.load(true);
        }
    }

    callNext() {
        return this.run("action_call_next", null, _t("Nomor berikutnya dipanggil."));
    }
    call(ticket) {
        return this.run("action_call", [ticket.id], _t("%s dipanggil.", ticket.name));
    }
    recall(ticket) {
        return this.run("action_recall", [ticket.id], _t("%s dipanggil ulang.", ticket.name));
    }
    startService(ticket) {
        return this.run("action_start_service", [ticket.id]);
    }
    markAbsent(ticket) {
        return this.run("action_mark_absent", [ticket.id]);
    }
    finish(ticket) {
        return this.run("action_finish", [ticket.id], _t("%s selesai dikerjakan.", ticket.name));
    }
    counterCall(ticket) {
        return this.run("action_counter_call", [ticket.id], _t("%s dipanggil ke kasir.", ticket.name));
    }
    backToQueue(ticket) {
        return this.run("action_back_to_queue", [ticket.id]);
    }

    openWizard(resModel, context) {
        return this.action.doAction(
            {
                type: "ir.actions.act_window",
                res_model: resModel,
                views: [[false, "form"]],
                target: "new",
                context,
            },
            { onClose: () => this.load(true) }
        );
    }
    transfer(ticket) {
        return this.openWizard("antrian.transfer.wizard", { default_queue_id: ticket.id });
    }
    cancel(ticket) {
        return this.openWizard("antrian.cancel.wizard", { default_queue_ids: [ticket.id] });
    }
    openDetail(ticket) {
        return this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "antrian.queue",
            res_id: ticket.id,
            views: [[false, "form"]],
            target: "current",
        });
    }

    canCall(ticket) {
        const sa = this.state.data && this.state.data.sa;
        return sa && !(sa.booking_only && ticket.queue_type !== "booking") && !this.state.data.called.length;
    }
}

registry.category("actions").add("bengkel_antrian.sa_dashboard", SaDashboard);
