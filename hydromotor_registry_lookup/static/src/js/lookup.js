import { CharField, charField } from "@web/views/fields/char/char_field";
import { useService } from "@web/core/utils/hooks";
import { registry } from "@web/core/registry";
import { useState } from "@odoo/owl";
import { ConfirmationDialog } from "@web/core/confirmation_dialog/confirmation_dialog";

const keys = ["name", "street", "city", "zip", "country_id", "street2", "state_id", "hm_mol_bg", "vat"];

class RegistryDialog extends ConfirmationDialog {
    static template = "hydromotor_registry_lookup.RegistryDialog";
    static props = {...ConfirmationDialog.props, names: Array, hasMol: Boolean};
    setup() {
        super.setup();
        this.choice = useState({value: this.props.names.length === 1 ? this.props.names[0] : ""});
    }
    async _confirm() {
        return this.execButton(() => this.props.confirm(this.choice.value));
    }
}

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
            const checkedVAT = out.vat_status === "valid" && out.vat_number === "BG" + eik;
            if (checkedVAT && !r.data.vat) b.vat = out.vat_number;
            const vatLine = r.data.vat ? "Въведеният ДДС № няма да се промени."
                : checkedVAT ? `ДДС №: ${out.vat_number} (потвърден във VIES)`
                : out.vat_status === "invalid" ? "ДДС №: VIES не потвърди номера. Полето остава празно."
                : "ДДС №: проверката във VIES е недостъпна. Полето остава празно.";
            const body = `${v.name}\nЕИК: ${eik}\n${vatLine}\nАдрес: ${[v.street,v.zip,v.city].filter(Boolean).join(", ")}\nПредставители: ${out.representatives.join(", ") || "—"}\nНачин: ${out.rule || "—"}\nПопълват се само празни данни. Записваш отделно с „Запази“.`;
            const names = [...new Set(out.representatives.map(s => s.trim()).filter(Boolean))];
            this.dialog.add(RegistryDialog, {title:"Справка от Търговския регистър", body,
                names, hasMol:Boolean(r.data.hm_mol_bg), confirmLabel:"Попълни формуляра",
                cancelLabel:"Отказ", cancel:() => {}, confirm:async (selected = names.length === 1 ? names[0] : "") => {
                if (r.resId || eik !== currentEik() || before !== snapshot()) {
                    this.notification.add("Формулярът е променен. Направи нова справка.", {type:"warning"}); return;
                }
                if (!r.data.hm_mol_bg && selected && names.includes(selected)) {
                    b.hm_mol_bg = selected;
                }
                await r.update(b);
            }});
        } catch (e) {
            this.notification.add(e.data?.message || "Справката не е налична. Няма попълнени данни.", {type:"warning"});
        } finally { this.state.busy = false; }
    }
}
registry.category("fields").add("hm_registry_lookup", {...charField, component:RegistryField});
