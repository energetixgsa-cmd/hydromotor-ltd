import { CharField, charField } from "@web/views/fields/char/char_field";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { useState } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

const keys = ["name", "street", "city", "zip", "country_id", "street2", "state_id"];
class RegistryField extends CharField {
    static template = "hydromotor_registry_lookup.RegistryField";
    setup() {
        super.setup();
        this.orm = useService("orm");
        this.dialog = useService("dialog");
        this.notification = useService("notification");
        this.state = useState({busy: false});
    }
    async fetchCompany() {
        const r = this.props.record;
        if (this.state.busy || r.resId || this.props.readonly) return;
        const currentEik = () => this.input.el?.value.trim();
        const snapshot = () => JSON.stringify(keys.map(k => r.data[k]));
        const eik = currentEik(), before = snapshot();
        this.state.busy = true;
        try {
            const out = await this.orm.call("res.partner", "hm_registry_preview", [eik]);
            if (r.resId || eik !== currentEik() || before !== snapshot()) {
                this.notification.add("Формулярът е променен. Направи нова справка.", {type:"warning"}); return;
            }
            if (out.matches.length) {
                this.notification.add("Използвай съществуващата карта: " + out.matches.map(x => `${x.name} (№${x.id}${x.active ? "" : ", архивирана"})`).join(", "), {type:"warning",sticky:true});
                return;
            }
            const v = out.values;
            const country = r.data.country_id?.id || r.data.country_id?.[0];
            if (country && country !== v.country_id) {
                this.notification.add("Избраната държава не е България. Провери формуляра.", {type:"warning"}); return;
            }
            const b = {company_registry:eik};
            if (!r.data.name) b.name = v.name;
            if (!["street","street2","city","state_id","zip"].some(k => r.data[k])) {
                for (const k of ["street","zip","city"]) if (v[k]) b[k] = v[k];
            }
            if (!country) b.country_id = {id:v.country_id, display_name:out.country_name};
            const body = `${v.name}\nЕИК: ${eik}\nАдрес: ${[v.street,v.zip,v.city].filter(Boolean).join(", ")}\nПредставители: ${out.representatives.join(", ") || "—"}\nНачин: ${out.rule || "—"}\nПопълват се само празни данни. Записваш отделно с „Запази“.`;
            this.dialog.add(ConfirmationDialog, {title:"Справка от Търговския регистър", body, confirmLabel:"Попълни формуляра", cancelLabel:"Отказ", confirm:async () => {
                if (r.resId || eik !== currentEik() || before !== snapshot()) {
                    this.notification.add("Формулярът е променен. Направи нова справка.", {type:"warning"}); return;
                }
                await r.update(b);
            }});
        } catch (e) {
            this.notification.add(e.data?.message || "Справката не е налична. Няма попълнени данни.", {type:"warning"});
        } finally { this.state.busy = false; }
    }
}
registry.category("fields").add("hm_registry_lookup", {...charField, component:RegistryField});
