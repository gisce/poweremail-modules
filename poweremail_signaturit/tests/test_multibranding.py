# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function

import mock
from destral import testing


class TestCertifiedEmailBranding(testing.OOTestCaseWithCursor):

    def setUp(self):
        super(TestCertifiedEmailBranding, self).setUp()
        pool = self.openerp.pool
        self.branding_obj = pool.get('giscedata.signatura.multibranding')
        self.poweracc_obj = pool.get('poweremail.core_accounts')
        self.mailbox_obj = pool.get('poweremail.mailbox')
        self.template_obj = pool.get('poweremail.templates')
        self.partner_obj = pool.get('res.partner')
        imd_obj = pool.get('ir.model.data')

        self.signature_account_id = imd_obj.get_object_reference(
            self.cursor, self.uid, 'giscedata_signatura_documents_signaturit',
            'giscedata_signature_provider_account_0001'
        )[1]
        self.other_account_id = imd_obj.get_object_reference(
            self.cursor, self.uid, 'giscedata_signatura_documents_signaturit',
            'giscedata_signature_provider_account_0002'
        )[1]
        self.poweracc_id = self.poweracc_obj.create(self.cursor, self.uid, {
            'email_id': 'sender@example.com',
            'company': 'yes',
            'smtpport': 1,
            'smtpserver': '',
        })
        self.partner_id = self.partner_obj.create(self.cursor, self.uid, {
            'name': 'Certified email recipient',
            'lang': 'en_US',
        })
        model_id = imd_obj.get_object_reference(
            self.cursor, self.uid, 'base', 'model_res_partner'
        )[1]
        template_id = self.template_obj.create(self.cursor, self.uid, {
            'name': 'Certified email branding',
            'object_name': model_id,
            'template_language': 'mako',
            'lang': '${object.lang}',
            'enforce_from_account': self.poweracc_id,
        })
        self.mail_id = self.mailbox_obj.create(self.cursor, self.uid, {
            'pem_subject': 'Certified email',
            'pem_account_id': self.poweracc_id,
            'template_id': template_id,
            'reference': 'res.partner,{0}'.format(self.partner_id),
        })

    def _create_branding(self, branding, lang='en_US', account_id=None,
                         branding_type='certified_email', active=True):
        return self.branding_obj.create(self.cursor, self.uid, {
            'branding_id': branding,
            'account_id': account_id or self.signature_account_id,
            'lang': lang,
            'type': branding_type,
            'active': active,
        })

    def _send(self):
        return self.poweracc_obj.send_mail_certificat(
            self.cursor, self.uid, [self.poweracc_id],
            {'To': 'recipient@example.com', 'FROM': 'sender@example.com'},
            subject='Certified email', body={'html': '<p>Certified email</p>'},
            context={'poweremail_id': self.mail_id, 'lang': 'en_US'}
        )

    @mock.patch('signaturit_sdk.signaturit_client.SignaturitClient.create_email')
    def test_selects_email_branding_by_account_and_template_language(self, create_email):
        lang_obj = self.openerp.pool.get('res.lang')

        create_email.return_value = {'id': 'certified-email-id'}
        self._create_branding('document-branding', branding_type='signature')
        self._create_branding('other-account-branding', account_id=self.other_account_id)
        self._create_branding('inactive-branding', active=False)
        self._create_branding('english-email-branding')

        self.assertTrue(self._send())
        self.assertEqual(create_email.call_args[1]['params'].get('branding_id'),
                         'english-email-branding')

        lang_ids = lang_obj.search(self.cursor, self.uid, [('code', '=', 'ca_ES')], context={'active_test': False})
        if lang_ids:
            lang_obj.write(self.cursor, self.uid, lang_ids, {'active': True})
        else:
            lang_obj.create(self.cursor, self.uid, {'code': 'ca_ES', 'name': 'Catalan'})
        self.partner_obj.write(self.cursor, self.uid, self.partner_id, {'lang': 'ca_ES'})
        self._create_branding('catalan-email-branding', lang='ca_ES')

        self.assertTrue(self._send())
        self.assertEqual(create_email.call_args[1]['params'].get('branding_id'),
                         'catalan-email-branding')

    @mock.patch('signaturit_sdk.signaturit_client.SignaturitClient.create_email')
    def test_signature_branding_does_not_change_certified_email(self, create_email):
        create_email.return_value = {'id': 'certified-email-id'}
        self._create_branding('document-branding', branding_type='signature')

        with mock.patch.object(self.template_obj, 'get_email_lang') as get_email_lang:
            self.assertTrue(self._send())
            get_email_lang.assert_not_called()
        self.assertNotIn('branding_id', create_email.call_args[1]['params'])

    @mock.patch('signaturit_sdk.signaturit_client.SignaturitClient.create_email')
    def test_inactive_email_branding_is_ignored(self, create_email):
        create_email.return_value = {'id': 'certified-email-id'}
        self._create_branding('inactive-branding', active=False)

        self.assertTrue(self._send())
        self.assertNotIn('branding_id', create_email.call_args[1]['params'])
