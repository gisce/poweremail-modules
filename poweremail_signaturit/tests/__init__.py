# -*- coding: utf-8 -*-
from test_download_audit_trail import *
from .test_multibranding import *

from addons import get_module_resource
from destral import testing
from destral.patch import PatchNewCursors
from signaturit_sdk.signaturit_client import SignaturitClient
from destral.transaction import Transaction
from osv.orm import except_orm
import mock
from addons import get_module_resource
from tools import config


class TestPoweremailSignaturit(testing.OOTestCaseWithCursor):

    @mock.patch("signaturit_sdk.signaturit_client.SignaturitClient.get_email")
    def test_update_poweremail_certificat_state(self, mocked):
        cursor = self.cursor
        uid = self.uid
        pool = self.openerp.pool

        poweracc_o = pool.get("poweremail.core_accounts")
        poweremail_o = pool.get("poweremail.mailbox")

        paid = poweracc_o.create(cursor, uid, {
            'email_id': "algunmail@gisce.net",
            'company': "yes",
            'smtpport': 1,
            'smtpserver': ""
        })
        pwid = poweremail_o.create(cursor, uid, {
            'pem_subject': "Test Mail",
            'pem_account_id': paid,
            'certificat_signature_id': "123456789",
            'certificat_state': "init",
            'certificat': True
        })
        with PatchNewCursors():
            # Primer provem que s'actualitza be quan li diguem que s'ha enviat el email
            resource = get_module_resource('poweremail_signaturit', 'tests', 'fixtures', 'email_sent_res.json')
            with open(resource, 'r') as demo_file:
                response = demo_file.read()
            mocked.return_value = eval(response)
            self.assertEqual(poweremail_o.read(cursor, uid, pwid, ['certificat_state'])['certificat_state'], "init")
            poweremail_o.update_poweremail_certificat_state(cursor, uid, [])
            self.assertEqual(poweremail_o.read(cursor, uid, pwid, ['certificat_state'])['certificat_state'], "email_delivered")

            # Ara procem provem que s'actualitza be quan li diguem que s'ha obert el email
            resource = get_module_resource('poweremail_signaturit', 'tests', 'fixtures', 'email_opened_res.json')
            with open(resource, 'r') as demo_file:
                response = demo_file.read()
            mocked.return_value = eval(response)
            poweremail_o.write(cursor, uid, pwid, {'certificat_state': 'init'})
            self.assertEqual(poweremail_o.read(cursor, uid, pwid, ['certificat_state'])['certificat_state'], "init")
            poweremail_o.update_poweremail_certificat_state(cursor, uid, [])
            self.assertEqual(poweremail_o.read(cursor, uid, pwid, ['certificat_state'])['certificat_state'], "email_opened")

            # Ara procem provem que s'actualitza be quan li diguem que s'ha obert el document
            resource = get_module_resource('poweremail_signaturit', 'tests', 'fixtures', 'document_opened_res.json')
            with open(resource, 'r') as demo_file:
                response = demo_file.read()
            mocked.return_value = eval(response)
            self.assertEqual(poweremail_o.read(cursor, uid, pwid, ['certificat_state'])['certificat_state'], "email_opened")
            poweremail_o.update_poweremail_certificat_state(cursor, uid, [])
            self.assertEqual(poweremail_o.read(cursor, uid, pwid, ['certificat_state'])['certificat_state'], "document_opened")

            # Ara procem provem que s'actualitza be quan li diguem que s'ha descarregat el document. Encara que s'hagi
            # descarregat, com que l'estat final es "document obert", no ens actualitzara a document_descarregat i es
            # quedara amb el document_obert
            resource = get_module_resource('poweremail_signaturit', 'tests', 'fixtures', 'document_downloaded_res.json')
            with open(resource, 'r') as demo_file:
                response = demo_file.read()
            mocked.return_value = eval(response)
            poweremail_o.write(cursor, uid, pwid, {'certificat_state': 'init'})
            self.assertEqual(poweremail_o.read(cursor, uid, pwid, ['certificat_state'])['certificat_state'], "init")
            poweremail_o.update_poweremail_certificat_state(cursor, uid, [])
            self.assertEqual(poweremail_o.read(cursor, uid, pwid, ['certificat_state'])['certificat_state'], "document_opened")

    @mock.patch("signaturit_sdk.signaturit_client.SignaturitClient.create_email")
    def test_send_mail_certificat_fails_and_returns_false(self, mock_create_email):
        cursor = self.cursor
        uid = self.uid
        pool = self.openerp.pool
        poweracc_o = pool.get("poweremail.core_accounts")
        poweremail_o = pool.get("poweremail.mailbox")

        ids = [
            poweracc_o.create(cursor, uid, {
                'email_id': "algunmail@gisce.net",
                'company': "yes",
                'smtpport': 1,
                'smtpserver': ""
            })
        ]
        # EMAIL INCORRECTE PERQUE DONGUI ERROR al fer la crida. Com que donara error no s'enviara cap mail,
        # per tant no fa falta que fem un mock
        addresses = {
            'To': "algunmailgisce.net",
            'FROM': "algunmailgisce.net"
        }
        subject = u"Email Certificat de Test"
        body = {'html': u"""Aixo es un email <b>certificat (test_send_mail_certificat)</b>"""}
        payload = {}
        pwid = poweremail_o.create(cursor, uid, {
            'pem_subject': subject,
            'pem_account_id': ids[0],
        })
        context = {
            'poweremail_id': pwid,
        }
        res = poweracc_o.send_mail_certificat(
            cursor, uid, ids, addresses, subject=subject, body=body, payload=payload, context=context
        )
        self.assertFalse(res)

    @mock.patch("signaturit_sdk.signaturit_client.SignaturitClient.create_email")
    def test_send_mail_certificat_ok_and_returns_true(self, mocked_create_email):
        cursor = self.cursor
        uid = self.uid
        pool = self.openerp.pool
        poweracc_o = pool.get("poweremail.core_accounts")
        poweremail_o = pool.get("poweremail.mailbox")

        # Per evitar anar enviant emails, fem un mock id espres validem que es crida com esperem
        mocked_create_email.return_value = {'id': "123456789"}

        compte_signaturit_company_1 = pool.get("ir.model.data").get_object_reference(cursor, uid, "giscedata_signatura_documents_signaturit", "giscedata_signature_provider_account_0001")[1]
        ids = [
            poweracc_o.create(cursor, uid, {
                'email_id': "algunmail@gisce.net",
                'company': "yes",
                'smtpport': 1,
                'smtpserver': ""
            })
        ]
        addresses = {
            'To': "eberloso@gisce.net",
            'FROM': "algunmail@gisce.net"
        }
        subject = u"Email Certificat de Test"
        body = {'html': u"""Aixo es un email <b>certificat (test_send_mail_certificat)</b>"""}
        payload = {}
        pwid = poweremail_o.create(cursor, uid, {
            'pem_subject': subject,
            'pem_account_id': ids[0],
        })
        context = {
            'poweremail_id': pwid,
        }
        res = poweracc_o.send_mail_certificat(
            cursor, uid, ids, addresses, subject=subject, body=body, payload=payload, context=context
        )
        self.assertTrue(res)
        mocked_create_email.assert_called_with(
            files=[],
            recipients=[{'name': 'eberloso@gisce.net', 'email': 'eberloso@gisce.net'}],
            subject=subject,
            body=body['html'],
            params={'type': "open_document", "recipients": {}}
        )
        # Si feia el mock de les dos coses alhora no ho sabia fer funcionar be perque un mock crida l'altre i es feia un lio
        with mock.patch('giscedata_signatura_documents_signaturit.giscedata_signature_providers.GiscedataSignatureProviderAccount.get_client') as mocked_get_client:
            poweracc_o.send_mail_certificat(
                cursor, uid, ids, addresses, subject=subject, body=body, payload=payload, context=context
            )
            mocked_get_client.assert_called_with(
                cursor,
                uid,
                compte_signaturit_company_1,
                context={'poweremail_id': pwid}
            )
