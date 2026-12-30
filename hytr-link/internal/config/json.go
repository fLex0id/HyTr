package config

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"reflect"
	"strings"
	"unicode/utf8"
)

// Decode rejects duplicate keys, unknown fields, trailing data and non-UTF8.
func Decode(b []byte, v any) error {
	if !utf8.Valid(b) {
		return errors.New("invalid UTF8")
	}
	d := json.NewDecoder(bytes.NewReader(b))
	d.UseNumber()
	if e := one(d, 0); e != nil {
		return e
	}
	if _, e := d.Token(); e != io.EOF {
		return errors.New("trailing JSON")
	}
	if e := exactNames(b, reflect.TypeOf(v)); e != nil {
		return e
	}
	d = json.NewDecoder(bytes.NewReader(b))
	d.DisallowUnknownFields()
	return d.Decode(v)
}
func one(d *json.Decoder, depth int) error {
	if depth > 16 {
		return errors.New("JSON nesting")
	}
	t, e := d.Token()
	if e != nil {
		return e
	}
	x, ok := t.(json.Delim)
	if !ok {
		return nil
	}
	switch x {
	case '{':
		m := map[string]bool{}
		for d.More() {
			k, e := d.Token()
			if e != nil {
				return e
			}
			s, ok := k.(string)
			if !ok || m[s] {
				return errors.New("duplicate JSON field")
			}
			m[s] = true
			if e = one(d, depth+1); e != nil {
				return e
			}
		}
	case '[':
		for d.More() {
			if e = one(d, depth+1); e != nil {
				return e
			}
		}
	default:
		return errors.New("bad delimiter")
	}
	_, e = d.Token()
	return e
}

// encoding/json accepts case-insensitive field matches by default; the wire and
// configuration schemas instead require exact spelling, including nested objects.
func exactNames(b []byte, typ reflect.Type) error {
	if typ == nil {
		return nil
	}
	for typ.Kind() == reflect.Pointer {
		typ = typ.Elem()
	}
	if bytes.Equal(bytes.TrimSpace(b), []byte("null")) {
		return nil
	}
	switch typ.Kind() {
	case reflect.Struct:
		var fields map[string]json.RawMessage
		if e := json.Unmarshal(b, &fields); e != nil {
			return e
		}
		allowed := map[string]reflect.Type{}
		for i := 0; i < typ.NumField(); i++ {
			f := typ.Field(i)
			if f.PkgPath != "" {
				continue
			}
			name := strings.Split(f.Tag.Get("json"), ",")[0]
			if name == "-" {
				continue
			}
			if name == "" {
				name = f.Name
			}
			allowed[name] = f.Type
		}
		for name, raw := range fields {
			child, ok := allowed[name]
			if !ok {
				return errors.New("unknown or noncanonical JSON field")
			}
			if e := exactNames(raw, child); e != nil {
				return e
			}
		}
	case reflect.Slice, reflect.Array:
		if typ.Elem().Kind() == reflect.Uint8 {
			return nil
		}
		var a []json.RawMessage
		if e := json.Unmarshal(b, &a); e != nil {
			return e
		}
		for _, raw := range a {
			if e := exactNames(raw, typ.Elem()); e != nil {
				return e
			}
		}
	}
	return nil
}
