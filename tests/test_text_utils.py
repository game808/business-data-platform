import unittest
from decimal import Decimal

from text_utils import decimal_amount, phone_digits, phone_key


class PhoneTests(unittest.TestCase):
    def test_digits_are_extracted_and_country_code_dropped(self):
        self.assertEqual(phone_digits('13800000001'), '13800000001')
        self.assertEqual(phone_digits('+86 138-0000-0001'), '13800000001')
        self.assertEqual(phone_digits(8613800000001), '13800000001')
        self.assertEqual(phone_digits('13800000001.0'), '13800000001')

    def test_non_numeric_input_still_yields_digits(self):
        self.assertEqual(phone_digits('号码 138 0000 0001'), '13800000001')
        self.assertEqual(phone_digits(None), '')
        self.assertEqual(phone_digits(''), '')

    def test_strict_key_requires_mobile_shape(self):
        self.assertEqual(phone_key('13800000001'), '13800000001')
        self.assertIsNone(phone_key('23800000001'))
        self.assertIsNone(phone_key('1380000000'))
        self.assertIsNone(phone_key(''))


class AmountTests(unittest.TestCase):
    def test_common_amount_shapes(self):
        self.assertEqual(decimal_amount('1234.5'), Decimal('1234.5'))
        self.assertEqual(decimal_amount('1,234.50'), Decimal('1234.50'))
        self.assertEqual(decimal_amount('30元'), Decimal('30'))
        self.assertEqual(decimal_amount(12), Decimal('12'))
        self.assertEqual(decimal_amount(Decimal('9.99')), Decimal('9.99'))

    def test_unparsable_values_return_none(self):
        for value in (None, '', ' ', '/', '-', 'abc', '30元整', True):
            self.assertIsNone(decimal_amount(value), value)

    def test_negative_and_zero_are_parsed_not_validated(self):
        self.assertEqual(decimal_amount('-5'), Decimal('-5'))
        self.assertEqual(decimal_amount('0'), Decimal('0'))


if __name__ == '__main__':
    unittest.main()
