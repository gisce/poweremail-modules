# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function

from osv import osv
from poweremail.poweremail_core import get_email_default_lang
from tools.translate import _
from signaturit_sdk.signaturit_client import SignaturitClient
from tools import config
import netsvc
import tools
import base64
import tempfile
import os


def get_signaturit_client():
    client = SignaturitClient(
        config['signaturit_token'],
        config.get('signaturit_production', False)
    )
    return client


class PoweremailCore(osv.osv):

    _inherit = 'poweremail.core_accounts'

    def get_signaturit_account_id(self, cursor, uid, poweremail_account_id, context=None):
        if context is None:
            context = {}
        process_obj = self.pool.get('giscedata.signatura.process')

        if isinstance(poweremail_account_id, (list, tuple)):
            poweremail_account_id = poweremail_account_id[0]
        company_id = 1
        if 'company_id' in self._columns:
            account = self.simple_browse(cursor, uid, poweremail_account_id, context=context)
            if account.company_id:
                company_id = account.company_id.id
        return process_obj.get_signature_account_id(
            cursor, uid, company_id, 'signaturit', context=context
        )

    def get_signaturit_client(self, cursor, uid, poweremail_account_id, context=None):
        """
        :param cursor:
        :param uid:
        :param poweremail_account_id: ID de poweremail.core_accounts
        :param context:
        :return: Retorna les credencials de signaturit a utilitzar per enviar el poweremail_id. Per saber quines
        credencials utilitzar es revisa el compte de poweremail vinculat al poweremail_id i s'obté la seva compañia.
        Llavors es busca la conta de signaturit donada d'alta per aquella companyia.
        No pot haver-hi més de un compte per companyia, per tant nomes hauria de haer-hi un resultat.
        """
        if context is None:
            context = {}
        signature_account_obj = self.pool.get('giscedata.signature.provider.account')

        # Compatibilitat enrera: si no existeix el model "giscedata.signature.provider.account" vol dir que el
        # refactor de Signaturit no està instalat al ERP, per tant continuarem funcionant com abans.
        if signature_account_obj and hasattr(signature_account_obj, 'get_client'):
            signature_account_id = self.get_signaturit_account_id(
                cursor, uid, poweremail_account_id, context=context
            )
            client = signature_account_obj.get_client(cursor, uid, signature_account_id, context=context)
        else:
            # Legacy, quan tots els ERPs estiguin a la v25.9 es podrar eliminar
            client = get_signaturit_client()
        return client

    def get_certified_email_branding_id(self, cursor, uid, poweremail_account_id, context=None):
        if context is None:
            context = {}
        branding_obj = self.pool.get('giscedata.signatura.multibranding')
        mailbox_obj = self.pool.get('poweremail.mailbox')
        template_obj = self.pool.get('poweremail.templates')

        if not branding_obj or 'type' not in branding_obj._columns:
            return False

        signature_account_id = self.get_signaturit_account_id(
            cursor, uid, poweremail_account_id, context=context
        )
        ctx = context.copy()
        ctx['active_test'] = True
        domain = [
            ('type', '=', 'certified_email'),
            ('account_id', '=', signature_account_id),
        ]
        if not branding_obj.search(cursor, uid, domain, limit=1, context=ctx):
            return False

        lang = context.get('lang') or get_email_default_lang()
        if context.get('poweremail_id'):
            mail = mailbox_obj.simple_browse(cursor, uid, context['poweremail_id'], context=context)
            if mail.template_id and mail.reference:
                record_id = int(mail.reference.split(',')[1])
                lang = template_obj.get_email_lang(
                    cursor, uid, mail.template_id, record_id, context=context
                )

        branding_ids = branding_obj.search(
            cursor, uid, domain + [('lang', '=', lang)], limit=1, context=ctx
        )
        if not branding_ids:
            return False
        branding = branding_obj.simple_browse(cursor, uid, branding_ids[0], context=context)
        return branding.branding_id

    def send_mail_certificat(self, cr, uid, ids, addresses, subject='', body=None, payload=None, context=None):
        """
        :return: 'True' si s'ha pogut enviar el email, altrament un missatge de error
        """
        if context is None:
            context = {}
        config_obj = self.pool.get('res.config')
        mailbox_obj = self.pool.get('poweremail.mailbox')

        def parse_body_html(pem_body_html, pem_body_text):
            html = pem_body_text if not pem_body_html else pem_body_html
            if (
                html and html.strip()[0] != '<' and
                "<br/>" not in html and
                "<br>" not in html
            ):
                html = html.replace('\n', '<br/>')
            return html

        client = self.get_signaturit_client(cr, uid, ids, context=context)
        if body is None:
            body = {}
        if payload is None:
            payload = {}

        if addresses is None or not addresses.get("To"):
            raise osv.except_osv(_(u"Error"), _(u"No s'ha especificat cap destinatari"))
        try:
            addresses_list = self.get_ids_from_dict(addresses)
        except Exception as error:
            return error

        # Subject
        subject = subject or context.get('subject', '') or ''

        # Body
        body_html = parse_body_html(
            pem_body_html=tools.ustr(body.get('html', '')),
            pem_body_text=tools.ustr(body.get('text', ''))
        )

        # Main Recivers
        recipients = []
        for reciver in addresses_list.get('To', []):
            recipients.append({
                'name': reciver,
                'email': reciver
            })

        # Other params
        params = dict()

        # Other recivers
        params['recipients'] = {}
        for key in addresses_list:
            key = key.lower()
            if key in ["to", "from", "all"]:
                continue
            if not addresses_list.get(key):
                continue
            if key not in params['recipients']:
                params['recipients'][key] = []
            for email_id in addresses_list[key]:
                params['recipients'][key].append({
                    'name': email_id,
                    'email': email_id
                })

        # Certified email type
        request_type = config_obj.get(cr, uid, "signaturit_email_request_type", "open_document")
        params['type'] = request_type
        branding_id = self.get_certified_email_branding_id(cr, uid, ids, context=context)
        if branding_id:
            params['branding_id'] = branding_id

        # Attachments
        documents = []
        tmp_dir = tempfile.mkdtemp(prefix='poweremail-signaturit-')
        for fname, fdata in payload.iteritems():
            fname = fname.replace("/", "")  # Pels que posen barres al numero de factura...
            document_path = os.path.join(tmp_dir, fname)
            with open(document_path, 'w') as tmp_document:
                tmp_document.write(base64.b64decode(fdata))
                documents.append(document_path)
        if len(documents) > 1:
            raise osv.except_osv("Error", _(u"No se puede envia más de un documento en un email certificado. Se estaban intentando enviar {0} documentos.").format(len(documents)))
        response = client.create_email(
            files=documents,
            recipients=recipients,
            subject=subject,
            body=body_html,
            params=params
        )
        res = False
        if "id" in response and context.get("poweremail_id"):
            mailbox_obj.write(cr, uid, context.get("poweremail_id"), {
                'certificat_signature_id': response.get("id"),
                'certificat_state': "email_processed"
            })
            res = True
        if "error" in response:
            res = response.get('error_message', response['error'])
        return res

    def get_mail_audit_trail(self, cr, uid, ids, audit_trail_id, context=None):
        if context is None:
            context = {}

        res = False
        client = self.get_signaturit_client(cr, uid, ids, context=context)
        mail_json = client.get_email(audit_trail_id)
        certificates = []
        if mail_json:
            certificates = mail_json.get('certificates', [])
        if not certificates:
            raise osv.except_osv(_("Error"), _("No hi ha certificats"))
        for certificat in certificates:  # només n'hi hauria d'haber 1
            certificates_id = certificat.get('id', None)
            res = client.download_email_audit_trail(audit_trail_id, certificates_id)
        return res


PoweremailCore()
